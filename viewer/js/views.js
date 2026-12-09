// Workspace Views:
// 1. Workbench Home (#dashboard): KPI strip + Watched Entities CRUD + Manual Reminders CRUD + Recent Updates & Today's Journal
// 2. Catalog Table (#catalog): Filterable, sortable multi-dimensional entity database table
// 3. Reports Center (#reports): Unified Daily / Weekly Markdown reports + Dreaming HTML intelligence reports
// 4. Health & Governance (#health): Doctor scan findings + stale nodes verification list + copy Agent repair commands
// 5. Embedded Dreaming Console (#dreaming): Integrated scheduler diagnosis & run audit viewer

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
} from './constants.js';
import {
  fetchDashboard,
  patchDashboard,
  fetchHealth,
  fetchKbText,
  withTokenHref,
  fetchDreamingRuns,
  fetchDreamingRunDetail,
  fetchDreamingDiagnosis,
  requestDreamingFeedback,
} from './api.js';
import {
  getMarkdownRenderer,
  parseDocumentEvidence,
  enhanceProseDOM,
} from './structured-doc.js';

// ---- 1. Aggregated Workbench Home (#dashboard) ------------------
export async function renderWorkbenchView(state, D, callbacks) {
  const { onNavigate, onShowCitation, onCopyText, showToast } = callbacks;

  if (!state.dashboardData && !state.dashboardLoading) {
    D.readerBody.innerHTML = `<div class="workbench-inner"><div class="settings-muted">正在加载工作台…</div></div>`;
  }

  try {
    state.dashboardLoading = true;
    state.dashboardData = await fetchDashboard();
  } catch (e) {
    state.dashboardError = e.message || String(e);
  } finally {
    state.dashboardLoading = false;
  }

  if (state.route?.view !== 'dashboard') return;

  const dash = state.dashboardData || { watches: [], reminders: [], operations: [], citations: [], editable: true };
  const watches = dash.watches || [];
  const reminders = dash.reminders || [];
  const operations = dash.operations || [];

  // Empty KB Onboarding State
  if (state.nodes.length === 0 && watches.length === 0 && reminders.length === 0) {
    D.readerBody.innerHTML = `<div class="reader-inner">
      <div class="wb-header">
        <div>
          <div class="wb-kicker">BYTEWORKER WORKBENCH</div>
          <h1 class="wb-title">开始使用知识库</h1>
          <div class="wb-sub">给 Byteworker 一份本地 Markdown 或资料链接，摄取成功后问一个问题，核对答案中的出处。</div>
        </div>
      </div>
      <div class="panel-box">
        <div class="panel-box-head"><span>三步建立可溯源工作记忆</span></div>
        <ul class="panel-list">
          <li class="panel-row">
            <div class="panel-row-main">
              <div class="panel-row-title">1. 收录第一份工作资料</div>
              <div class="panel-row-sub">在 AI 助手聊天框发送飞书文档、群聊时间段或本地 Markdown 文件路径</div>
            </div>
            <button type="button" class="action-btn" data-copy-cmd="/byteworker digest ">复制收录指令</button>
          </li>
          <li class="panel-row">
            <div class="panel-row-main">
              <div class="panel-row-title">2. 带出处随时追问</div>
              <div class="panel-row-sub">每条结论均附带 [E1] / [S1] 原始锚点、原文时间与置信度</div>
            </div>
            <button type="button" class="action-btn" data-copy-cmd="/byteworker search ">复制查询指令</button>
          </li>
          <li class="panel-row">
            <div class="panel-row-main">
              <div class="panel-row-title">3. 准备会前简报与持续跟进</div>
              <div class="panel-row-sub">在系统设置中管理定期 Digest 来源或按需启用 Dreaming 后台监测</div>
            </div>
            <button type="button" class="action-btn" id="empty-open-settings">${icon('gear', 12)} 打开设置</button>
          </li>
        </ul>
      </div>
    </div>`;
    D.readerBody.querySelectorAll('[data-copy-cmd]').forEach((btn) => {
      btn.addEventListener('click', () => onCopyText(btn.dataset.copyCmd, '已复制指令，可粘贴到 AI 助手对话中'));
    });
    document.getElementById('empty-open-settings')?.addEventListener('click', () => callbacks.openSettings());
    return;
  }

  const staleCount = state.nodes.filter((n) => n.status === 'stale').length;
  const totalReports =
    (state.reports.daily?.length || 0) +
    (state.reports.weekly?.length || 0) +
    (state.reports.dreaming?.length || 0);
  const errCount = state.health?.error_count || 0;
  const warnCount = state.health?.warning_count || 0;
  const healthValClass = errCount > 0 ? 'danger' : (warnCount > 0 || staleCount > 0 ? 'warn' : 'accent');
  const healthText = errCount > 0 ? `${errCount} 异常` : (warnCount > 0 ? `${warnCount} 提醒` : '正常');

  const citeMap = new Map();
  for (const c of dash.citations || []) {
    citeMap.set(c.label, {
      label: c.label,
      rawId: c.raw_id || '',
      sourceLabel: c.title || '原始来源',
      locator: c.source || '',
      sourceTime: c.source_time || '',
      ingested: c.ingested || '',
      confidence: c.confidence || '',
      url: c.url || '',
      rawPath: c.raw_id ? (state.raws[c.raw_id]?.path || `raw_data/${c.raw_id.replace(/^raw-/, '')}.md`) : '',
    });
  }

  const recentNodes = [...state.nodes]
    .sort((a, b) => updatedSortKey(b) - updatedSortKey(a))
    .slice(0, 10);

  D.readerBody.innerHTML = `<div class="workbench-inner">
    <header class="wb-header">
      <div>
        <div class="wb-kicker">INTELLIGENCE WORKBENCH · ${esc(dash.today_date || '')}</div>
        <h1 class="wb-title">工作台与长期看板</h1>
        <div class="wb-sub">聚合长期关注事项、手动提醒、知识库健康信号与近期沉淀节点</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" class="action-btn" id="wb-open-search">${icon('search', 12)} 全文检索 <span class="kbd">${esc(callbacks.primaryKeyHint)}K</span></button>
        <button type="button" class="action-btn" id="wb-copy-brief">${icon('terminal', 12)} 复制会前简报指令</button>
      </div>
    </header>

    <section class="kpi-strip" aria-label="知识库态势">
      <button type="button" class="kpi-card" data-nav="#catalog">
        <span class="kpi-label">知识实体总数</span>
        <span class="kpi-val">${state.nodes.length}</span>
        <span class="kpi-note">${staleCount ? `${staleCount} 个陈旧节点待核实` : '点击浏览多维目录 →'}</span>
      </button>
      <div class="kpi-card">
        <span class="kpi-label">长期关注专项</span>
        <span class="kpi-val accent">${watches.length}</span>
        <span class="kpi-note">${reminders.length} 条活跃看板提醒</span>
      </div>
      <button type="button" class="kpi-card" data-nav="#reports">
        <span class="kpi-label">报告与智能简报</span>
        <span class="kpi-val">${totalReports}</span>
        <span class="kpi-note">${state.reports.dreaming?.length || 0} 份 HTML 简报 · ${state.reports.daily?.length || 0} 日报</span>
      </button>
      <button type="button" class="kpi-card" data-nav="#health">
        <span class="kpi-label">健康与治理</span>
        <span class="kpi-val ${healthValClass}">${esc(healthText)}</span>
        <span class="kpi-note">${state.health?.pending_findings ? `${state.health.pending_findings} 条 Dreaming 待关注发现` : '查看 doctor 扫描详情 →'}</span>
      </button>
    </section>

    ${!dash.editable ? `<div class="supersede-banner warn" style="margin-bottom:20px">
      <div class="supersede-banner-left">
        ${icon('warn', 14)}
        <span>当前看板读取自旧版 <code>dashboard.md</code>（只读兼容）。迁移至 <code>settings.md</code> 后即可在网页直接增删关注项与提醒。</span>
      </div>
      <button type="button" class="action-btn" data-copy-migrate="/byteworker doctor">复制迁移指令</button>
    </div>` : ''}

    <section class="wb-section">
      <div class="wb-sec-head">
        <h2 class="wb-sec-title">${icon('pin', 15)}<span>长期关注</span></h2>
        ${dash.editable ? `<button type="button" class="action-btn" id="btn-toggle-add-watch">${icon('plus', 12)} 添加关注项</button>` : ''}
      </div>
      <form class="inline-form" id="form-add-watch" hidden style="border:1px solid var(--line);border-radius:var(--radius-md);margin-bottom:12px">
        <input id="watch-input-title" class="inline-input" placeholder="关注项名称（选节点后可自动填充）" required>
        <select id="watch-input-node" class="settings-select" style="min-width:180px">
          <option value="">— 可选：绑定知识节点 —</option>
          ${state.nodes.map((n) => `<option value="${esc(n.id)}" data-title="${esc(n.title)}">[${TYPE_LABEL[n.type]}] ${esc(n.title)}</option>`).join('')}
        </select>
        <input id="watch-input-note" class="inline-input" placeholder="关注重点（例如：里程碑延期与评审结论）">
        <button type="submit" class="action-btn primary">保存关注</button>
      </form>
      ${watches.length ? `<div class="watch-grid">${watches.map((w, idx) => {
        const citeBtns = (w.citations || []).map((cIdx) =>
          `<button type="button" class="evidence-ref" data-dash-cite="S${cIdx}">[S${cIdx}]</button>`
        ).join(' ');
        return `<article class="watch-card">
          <div class="watch-card-top">
            <div>
              <div class="watch-title">${esc(w.title)}</div>
              ${w.note && w.note !== '—' ? `<div class="watch-focus">关注点：${esc(w.note)}</div>` : ''}
            </div>
            <div style="display:flex;align-items:center;gap:6px">
              ${w.node_id && w.node_exists ? `<a class="nodelink" href="#node/${encodeURIComponent(w.node_id)}">${typeIcon(w.node_type || 'project', 11)}<span>打开节点</span></a>` : ''}
              ${dash.editable ? `<button type="button" class="tbtn" data-remove-watch="${idx}" title="移除此关注项">${icon('trash', 12)}</button>` : ''}
            </div>
          </div>
          <div class="watch-summary">${esc(w.summary)} ${citeBtns}</div>
        </article>`;
      }).join('')}</div>` : `<div class="panel-box"><div class="empty-state" style="padding:22px">暂无长期关注专项。可在浏览任意节点时点击右上角「关注到看板」，或点击上方「添加关注项」。</div></div>`}
    </section>

    <div class="wb-two-col">
      <section class="panel-box">
        <div class="panel-box-head">
          <span>最近更新节点</span>
          <a href="#catalog" class="action-btn">全部 ${state.nodes.length} 个节点 →</a>
        </div>
        <ul class="panel-list">
          ${recentNodes.map((n) => `<li>
            <a class="panel-row" href="#node/${encodeURIComponent(n.id)}">
              <div class="panel-row-main">
                <div class="panel-row-title">
                  ${typeIcon(n.type, 13)}
                  <span>${esc(n.title)}</span>
                  ${n.status === 'stale' ? '<span class="status-badge stale">陈旧</span>' : ''}
                  ${n.status === 'superseded' ? '<span class="status-badge superseded">已取代</span>' : ''}
                </div>
                ${n.tldr ? `<div class="panel-row-sub">${esc(n.tldr)}</div>` : ''}
              </div>
              ${updatedChip(n)}
            </a>
          </li>`).join('')}
        </ul>
      </section>

      <div style="display:flex;flex-direction:column;gap:16px">
        <section class="panel-box">
          <div class="panel-box-head">
            <span>看板手动提醒 (${reminders.length})</span>
          </div>
          ${dash.editable ? `<form class="inline-form" id="form-add-reminder">
            <input id="reminder-input-text" class="inline-input" placeholder="新增一条跟进提醒…" required>
            <button type="submit" class="action-btn">${icon('plus', 11)} 添加</button>
          </form>` : ''}
          ${reminders.length ? `<ul class="panel-list">${reminders.map((rem, idx) => `<li class="panel-row">
            <div class="panel-row-main" style="white-space:pre-line;font-size:12.5px">${esc(rem)}</div>
            ${dash.editable ? `<button type="button" class="tbtn" data-remove-reminder="${idx}" title="移除提醒">${icon('x', 12)}</button>` : ''}
          </li>`).join('')}</ul>` : '<div class="empty-state" style="padding:18px">暂无手动提醒</div>'}
        </section>

        <section class="panel-box">
          <div class="panel-box-head">
            <span>今日知识库操作记录</span>
            <span class="updated">${operations.length} 条</span>
          </div>
          ${operations.length ? `<ul class="panel-list">${operations.slice().reverse().slice(0, 12).map((op) => `<li class="panel-row">
            <div class="panel-row-main" style="font-size:12px;color:var(--ink-2)">
              ${op.time ? `<code class="mono" style="color:var(--accent);margin-right:6px">${esc(op.time)}</code>` : ''}${esc(op.text)}
            </div>
          </li>`).join('')}</ul>` : '<div class="empty-state" style="padding:18px">今日暂无写入或更新记录</div>'}
        </section>
      </div>
    </div>
  </div>`;

  // Wire Workbench Interactions
  document.getElementById('wb-open-search')?.addEventListener('click', () => callbacks.openPalette());
  document.getElementById('wb-copy-brief')?.addEventListener('click', () =>
    onCopyText('/byteworker brief', '已复制会前简报指令，可粘贴到 AI 助手'));
  D.readerBody.querySelector('[data-copy-migrate]')?.addEventListener('click', (e) =>
    onCopyText(e.currentTarget.dataset.copyMigrate, '已复制检查与迁移指令'));
  D.readerBody.querySelectorAll('[data-nav]').forEach((btn) => {
    btn.addEventListener('click', () => onNavigate(btn.dataset.nav));
  });
  D.readerBody.querySelectorAll('[data-dash-cite]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const label = btn.dataset.dashCite;
      onShowCitation(btn, label, citeMap.get(label), null);
    });
  });

  // Add / Remove Watch
  const addWatchBtn = document.getElementById('btn-toggle-add-watch');
  const addWatchForm = document.getElementById('form-add-watch');
  const nodeSelect = document.getElementById('watch-input-node');
  const titleInput = document.getElementById('watch-input-title');
  addWatchBtn?.addEventListener('click', () => {
    addWatchForm.hidden = !addWatchForm.hidden;
    if (!addWatchForm.hidden) titleInput?.focus();
  });
  nodeSelect?.addEventListener('change', () => {
    const opt = nodeSelect.selectedOptions?.[0];
    if (opt?.dataset.title && !titleInput.value.trim()) {
      titleInput.value = opt.dataset.title;
    }
  });
  addWatchForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = titleInput.value.trim();
    if (!title) return;
    const nextWatches = [
      ...watches.map((w) => ({ title: w.title, node_id: w.node_id, note: w.note })),
      { title, node_id: nodeSelect.value, note: document.getElementById('watch-input-note').value.trim() || '持续跟进最新进展' },
    ];
    try {
      state.dashboardData = await patchDashboard({ watches: nextWatches });
      showToast('已添加到长期关注');
      renderWorkbenchView(state, D, callbacks);
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    }
  });

  D.readerBody.querySelectorAll('[data-remove-watch]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const idx = Number(btn.dataset.removeWatch);
      const nextWatches = watches
        .filter((_, i) => i !== idx)
        .map((w) => ({ title: w.title, node_id: w.node_id, note: w.note }));
      try {
        state.dashboardData = await patchDashboard({ watches: nextWatches });
        showToast('已移除关注项');
        renderWorkbenchView(state, D, callbacks);
      } catch (err) {
        showToast(`移除失败：${err.message}`);
      }
    });
  });

  // Add / Remove Reminder
  document.getElementById('form-add-reminder')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = document.getElementById('reminder-input-text');
    const text = input.value.trim();
    if (!text) return;
    try {
      state.dashboardData = await patchDashboard({ reminders: [...reminders, text] });
      showToast('已添加看板提醒');
      renderWorkbenchView(state, D, callbacks);
    } catch (err) {
      showToast(`添加失败：${err.message}`);
    }
  });
  D.readerBody.querySelectorAll('[data-remove-reminder]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const idx = Number(btn.dataset.removeReminder);
      const nextReminders = reminders.filter((_, i) => i !== idx);
      try {
        state.dashboardData = await patchDashboard({ reminders: nextReminders });
        showToast('已移除看板提醒');
        renderWorkbenchView(state, D, callbacks);
      } catch (err) {
        showToast(`移除失败：${err.message}`);
      }
    });
  });
}

// ---- 2. Multi-Dimensional Catalog Table (#catalog) --------------
export function renderCatalogView(state, D, callbacks) {
  const { onNavigate } = callbacks;
  const f = state.catalogFilter;

  const filtered = state.nodes.filter((n) => {
    if (f.type && n.type !== f.type) return false;
    if (f.status === 'active' && !['current', 'effective', 'active'].includes(n.status)) return false;
    if (f.status === 'stale' && n.status !== 'stale') return false;
    if (f.status === 'superseded' && !['superseded', 'inactive'].includes(n.status)) return false;
    if (f.q) {
      const hay = `${n.id} ${n.title} ${n.tldr || ''} ${(n.tags || []).join(' ')}`.toLowerCase();
      if (!hay.includes(f.q.toLowerCase())) return false;
    }
    return true;
  });

  filtered.sort((a, b) => {
    const dir = f.sortDir === 'asc' ? 1 : -1;
    if (f.sortBy === 'title') {
      return dir * (a.title || a.id).localeCompare(b.title || b.id, 'zh-Hans-CN', { numeric: true });
    }
    if (f.sortBy === 'degree') {
      const da = (a.links?.length || 0) + (a.backlinks?.length || 0);
      const db = (b.links?.length || 0) + (b.backlinks?.length || 0);
      return dir * (da - db);
    }
    if (f.sortBy === 'verified') {
      return dir * ((a.last_verified || '').localeCompare(b.last_verified || ''));
    }
    return dir * (updatedSortKey(a) - updatedSortKey(b));
  });

  const typeCounts = Object.fromEntries(TYPE_ORDER.map((t) => [t, (state.byType[t] || []).length]));

  D.readerBody.innerHTML = `<div class="workbench-inner">
    <header class="wb-header">
      <div>
        <div class="wb-kicker">ENTITY DATABASE CATALOG</div>
        <h1 class="wb-title">全库多维实体目录</h1>
        <div class="wb-sub">按实体类型、生命周期状态、标签与双链关联度检索全库 ${state.nodes.length} 个知识节点</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <a href="#doc/context.md" class="action-btn">${icon('eye', 12)} 全局上下文 (context.md)</a>
        <a href="#doc/INDEX.md" class="action-btn">${icon('book', 12)} 查看原始 INDEX.md</a>
      </div>
    </header>

    <div class="catalog-filters">
      <button type="button" class="filter-pill ${!f.type ? 'on' : ''}" data-cat-type="">全部 (${state.nodes.length})</button>
      ${TYPE_ORDER.filter((t) => typeCounts[t] > 0).map((t) =>
        `<button type="button" class="filter-pill ${f.type === t ? 'on' : ''}" data-cat-type="${t}">${typeIcon(t, 12)}<span>${TYPE_LABEL[t]} (${typeCounts[t]})</span></button>`
      ).join('')}
    </div>

    <div class="catalog-filters" style="justify-content:space-between">
      <div style="display:flex;gap:6px;flex-wrap:wrap">
        ${[
          ['', '全部状态'],
          ['active', '现行 / 生效'],
          ['stale', '陈旧待核'],
          ['superseded', '已取代 / 归档'],
        ].map(([val, label]) =>
          `<button type="button" class="filter-pill ${f.status === val ? 'on' : ''}" data-cat-status="${val}">${label}</button>`
        ).join('')}
      </div>
      <input id="catalog-q" class="inline-input" style="max-width:260px" value="${esc(f.q)}" placeholder="按标题 / ID / #标签 / TL;DR 筛选…">
    </div>

    <div class="data-table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th><button type="button" data-cat-sort="title">实体标题与摘要 ${f.sortBy === 'title' ? (f.sortDir === 'asc' ? '↑' : '↓') : ''}</button></th>
            <th>类型</th>
            <th>状态</th>
            <th>标签</th>
            <th><button type="button" data-cat-sort="degree">双链 ${f.sortBy === 'degree' ? (f.sortDir === 'asc' ? '↑' : '↓') : ''}</button></th>
            <th><button type="button" data-cat-sort="updated">最近更新 ${f.sortBy === 'updated' ? (f.sortDir === 'asc' ? '↑' : '↓') : ''}</button></th>
            <th><button type="button" data-cat-sort="verified">上次核实 ${f.sortBy === 'verified' ? (f.sortDir === 'asc' ? '↑' : '↓') : ''}</button></th>
          </tr>
        </thead>
        <tbody>
          ${filtered.length ? filtered.map((n) => {
            const degree = (n.links?.length || 0) + (n.backlinks?.length || 0);
            return `<tr data-row-node="${esc(n.id)}">
              <td style="max-width:390px">
                <div style="font-weight:600;color:var(--ink)">${esc(n.title)}</div>
                ${n.tldr ? `<div class="panel-row-sub">${esc(n.tldr)}</div>` : `<div class="panel-row-sub mono">${esc(n.id)}</div>`}
              </td>
              <td><span class="tchip ${n.type}">${typeIcon(n.type, 11)}<span>${TYPE_LABEL[n.type]}</span></span></td>
              <td><span class="status-badge ${esc(n.status)}">${esc(STATUS_LABEL[n.status] || n.status)}</span></td>
              <td><div style="display:flex;gap:4px;flex-wrap:wrap">${(n.tags || []).slice(0, 3).map((t) => `<span class="tag">#${esc(t)}</span>`).join('')}</div></td>
              <td class="mono">${degree}</td>
              <td class="mono">${esc(n.updated || '—')}</td>
              <td class="mono">${esc(n.last_verified || '—')}</td>
            </tr>`;
          }).join('') : `<tr><td colspan="7" class="empty-state">没有符合当前筛选条件的节点</td></tr>`}
        </tbody>
      </table>
    </div>
  </div>`;

  D.readerBody.querySelectorAll('[data-cat-type]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.catalogFilter.type = btn.dataset.catType;
      renderCatalogView(state, D, callbacks);
    });
  });
  D.readerBody.querySelectorAll('[data-cat-status]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.catalogFilter.status = btn.dataset.catStatus;
      renderCatalogView(state, D, callbacks);
    });
  });
  D.readerBody.querySelectorAll('[data-cat-sort]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const col = btn.dataset.catSort;
      if (state.catalogFilter.sortBy === col) {
        state.catalogFilter.sortDir = state.catalogFilter.sortDir === 'asc' ? 'desc' : 'asc';
      } else {
        state.catalogFilter.sortBy = col;
        state.catalogFilter.sortDir = col === 'title' ? 'asc' : 'desc';
      }
      renderCatalogView(state, D, callbacks);
    });
  });
  const qInput = document.getElementById('catalog-q');
  qInput?.addEventListener('input', (e) => {
    const pos = e.target.selectionStart ?? e.target.value.length;
    state.catalogFilter.q = e.target.value;
    renderCatalogView(state, D, callbacks);
    const nextInput = document.getElementById('catalog-q');
    if (nextInput) {
      nextInput.focus({ preventScroll: true });
      nextInput.setSelectionRange(pos, pos);
    }
  });
  D.readerBody.querySelectorAll('[data-row-node]').forEach((tr) => {
    tr.addEventListener('click', () => onNavigate(`#node/${encodeURIComponent(tr.dataset.rowNode)}`));
  });
}

// ---- 3. Unified Reports Center (#reports) -----------------------
export async function renderReportsView(state, D, callbacks) {
  const { onNavigate, onShowCitation, onCopyText } = callbacks;
  const { daily = [], weekly = [], dreaming = [] } = state.reports;

  let { kind = '', key = '' } = state.route;
  if (!kind) {
    if (dreaming.length) { kind = 'dreaming'; key = dreaming[0].id; }
    else if (daily.length) { kind = 'daily'; key = daily[0]; }
    else if (weekly.length) { kind = 'weekly'; key = weekly[0]; }
    else { kind = 'daily'; key = ''; }
  }
  if (kind === 'daily' && !key && daily.length) key = daily[0];
  if (kind === 'weekly' && !key && weekly.length) key = weekly[0];
  if (kind === 'dreaming' && !key && dreaming.length) key = dreaming[0].id;

  const listItems = [];
  if (kind === 'dreaming') {
    for (const r of dreaming) {
      listItems.push({ id: r.id, label: `${r.job} · ${r.period}`, href: `#reports/dreaming/${encodeURIComponent(r.id)}`, htmlUrl: r.html_url });
    }
  } else if (kind === 'weekly') {
    for (const k of weekly) {
      listItems.push({ id: k, label: `周报 ${k}`, href: `#reports/weekly/${encodeURIComponent(k)}` });
    }
  } else {
    for (const k of daily) {
      listItems.push({ id: k, label: `日报 ${k}`, sub: relTime(k), href: `#reports/daily/${encodeURIComponent(k)}` });
    }
  }

  D.readerBody.innerHTML = `<div class="workbench-inner">
    <header class="wb-header">
      <div>
        <div class="wb-kicker">REPORTS & BRIEFINGS</div>
        <h1 class="wb-title">报告与智能简报中心</h1>
        <div class="wb-sub">统一查阅日报、周报与 Dreaming 生成的交互式 HTML 简报</div>
      </div>
      <div class="catalog-filters" style="margin:0">
        <button type="button" class="filter-pill ${kind === 'daily' ? 'on' : ''}" data-rep-kind="daily">日报 (${daily.length})</button>
        <button type="button" class="filter-pill ${kind === 'weekly' ? 'on' : ''}" data-rep-kind="weekly">周报 (${weekly.length})</button>
        <button type="button" class="filter-pill ${kind === 'dreaming' ? 'on' : ''}" data-rep-kind="dreaming">Dreaming 简报 (${dreaming.length})</button>
      </div>
    </header>

    <div class="split-view">
      <aside class="panel-box">
        <div class="panel-box-head"><span>归档周期</span><span class="updated">${listItems.length}</span></div>
        ${listItems.length ? `<ul class="panel-list" style="max-height:65vh;overflow-y:auto">${listItems.map((it) => `<li>
          <a class="panel-row ${it.id === key ? 'on' : ''}" href="${it.href}" style="${it.id === key ? 'background:var(--bg-active);color:var(--accent)' : ''}">
            <span class="mono" style="font-size:12px;font-weight:600">${esc(it.label)}</span>
            ${it.sub ? `<span class="updated">${esc(it.sub)}</span>` : ''}
          </a>
        </li>`).join('')}</ul>` : `<div class="empty-state" style="padding:20px">暂无此类报告</div>`}
      </aside>

      <div id="report-stage">
        <div class="panel-box"><div class="empty-state">加载报告内容…</div></div>
      </div>
    </div>
  </div>`;

  D.readerBody.querySelectorAll('[data-rep-kind]').forEach((btn) => {
    btn.addEventListener('click', () => onNavigate(`#reports/${btn.dataset.repKind}`));
  });

  const stage = document.getElementById('report-stage');
  if (!key || !listItems.length) {
    stage.innerHTML = `<div class="panel-box"><div class="empty-state">
      <p>当前尚未生成${kind === 'weekly' ? '周报' : kind === 'dreaming' ? ' Dreaming 简报' : '日报'}。</p>
      <button type="button" class="action-btn" id="copy-report-setup">${icon('terminal', 12)} 复制自动报告配置指令</button>
    </div></div>`;
    document.getElementById('copy-report-setup')?.addEventListener('click', () =>
      onCopyText('帮我设置自动日报和周报', '已复制指令，可发送给 AI 助手'));
    return;
  }

  if (kind === 'dreaming') {
    const selected = dreaming.find((r) => r.id === key) || dreaming[0];
    if (!selected) return;
    const iframeUrl = withTokenHref(selected.html_url);
    stage.innerHTML = `<div>
      <div style="display:flex;justify-content:flex-end;margin-bottom:8px">
        <a class="action-btn" href="${esc(iframeUrl)}" target="_blank" rel="noopener noreferrer">${icon('external', 12)} 在独立窗口打开完整 HTML 报告</a>
      </div>
      <iframe class="report-iframe" src="${esc(iframeUrl)}" title="${esc(selected.id)}"></iframe>
    </div>`;
    return;
  }

  try {
    const relPath = `reports/${kind}/${key}.md`;
    const mdText = await fetchKbText(relPath, state.reloadToken);
    const md = getMarkdownRenderer();
    const evidenceMap = parseDocumentEvidence(mdText, state.raws);
    stage.innerHTML = `<div class="panel-box" style="padding:24px 32px;background:var(--bg-canvas)">
      <div class="prose prose-scope" id="report-prose">${md.render(mdText)}</div>
    </div>`;
    enhanceProseDOM(document.getElementById('report-prose'), {
      byId: state.byId,
      evidenceMap,
      onNavigateNode: (nid) => onNavigate(`#node/${encodeURIComponent(nid)}`),
      onShowCitation,
    });
  } catch (e) {
    stage.innerHTML = `<div class="err"><strong>读取报告失败</strong><br>${esc(e.message)}</div>`;
  }
}

// ---- 4. Health & Governance Center (#health) --------------------
export async function renderHealthView(state, D, callbacks) {
  const { onCopyText, showToast } = callbacks;
  D.readerBody.innerHTML = `<div class="workbench-inner"><div class="settings-muted">正在执行只读健康扫描…</div></div>`;
  try {
    state.health = await fetchHealth();
    callbacks.updateHealthIndicator?.();
  } catch (e) {
    D.readerBody.innerHTML = `<div class="err"><strong>健康扫描失败</strong><br>${esc(e.message)}</div>`;
    return;
  }
  if (state.route?.view !== 'health') return;

  const h = state.health;
  const errors = h.errors || [];
  const warnings = h.warnings || [];
  const staleNodes = state.nodes.filter((n) => n.status === 'stale');

  D.readerBody.innerHTML = `<div class="workbench-inner">
    <header class="wb-header">
      <div>
        <div class="wb-kicker">KNOWLEDGE GOVERNANCE & DOCTOR</div>
        <h1 class="wb-title">知识库健康与治理中心</h1>
        <div class="wb-sub">只读检测索引一致性、断链、来源契约与陈旧待核实节点</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" class="action-btn" id="btn-rescan-health">${icon('refresh', 12)} 重新扫描</button>
        <button type="button" class="action-btn primary" id="btn-copy-doctor">${icon('terminal', 12)} 复制 doctor 检查修复指令</button>
      </div>
    </header>

    <section class="kpi-strip">
      <div class="kpi-card">
        <span class="kpi-label">严重错误 (Errors)</span>
        <span class="kpi-val ${errors.length ? 'danger' : 'accent'}">${errors.length}</span>
        <span class="kpi-note">需确认修复的结构或契约问题</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">规范警告 (Warnings)</span>
        <span class="kpi-val ${warnings.length ? 'warn' : ''}">${warnings.length}</span>
        <span class="kpi-note">可自动修复或历史快照提示</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">陈旧标记节点 (Stale)</span>
        <span class="kpi-val ${staleNodes.length ? 'warn' : ''}">${staleNodes.length}</span>
        <span class="kpi-note">建议补充新资料后重新核实</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Dreaming 待关注发现</span>
        <span class="kpi-val">${h.pending_findings || 0}</span>
        <span class="kpi-note">后台沉淀的潜在业务变化</span>
      </div>
    </section>

    ${errors.length ? `<section class="wb-section">
      <div class="wb-sec-head"><h2 class="wb-sec-title" style="color:var(--sig-danger)">${icon('warn', 15)}<span>严重异常 (${errors.length})</span></h2></div>
      <div class="panel-box"><ul class="panel-list">${errors.map((item) => `<li class="panel-row">
        <div class="panel-row-main">
          <div class="panel-row-title"><code class="mono" style="color:var(--sig-danger)">${esc(item.code)}</code><span>${esc(item.message)}</span></div>
          <div class="panel-row-sub mono">${esc(item.path || '')}${item.repair ? ` · 修复建议：${esc(item.repair)}` : ''}</div>
        </div>
      </li>`).join('')}</ul></div>
    </section>` : ''}

    ${warnings.length ? `<section class="wb-section">
      <div class="wb-sec-head"><h2 class="wb-sec-title" style="color:var(--sig-warn)">${icon('info', 15)}<span>改进与自动修复提示 (${warnings.length})</span></h2></div>
      <div class="panel-box"><ul class="panel-list">${warnings.map((item) => `<li class="panel-row">
        <div class="panel-row-main">
          <div class="panel-row-title"><code class="mono">${esc(item.code)}</code><span>${esc(item.message)}</span></div>
          <div class="panel-row-sub mono">${esc(item.path || '')}${item.repair ? ` · ${esc(item.repair)}` : ''}</div>
        </div>
      </li>`).join('')}</ul></div>
    </section>` : ''}

    ${!errors.length && !warnings.length ? `<div class="panel-box" style="margin-bottom:24px"><div class="empty-state" style="color:var(--sig-good)">
      ${icon('health', 22)}<div style="margin-top:6px;font-weight:600">知识库结构、索引与溯源契约全部健康通过</div>
    </div></div>` : ''}

    <section class="wb-section">
      <div class="wb-sec-head"><h2 class="wb-sec-title">${icon('clock', 15)}<span>标记为陈旧 (stale) 的节点 (${staleNodes.length})</span></h2></div>
      ${staleNodes.length ? `<div class="panel-box"><ul class="panel-list">${staleNodes.map((n) => `<li>
        <div class="panel-row">
          <a class="panel-row-main" href="#node/${encodeURIComponent(n.id)}">
            <div class="panel-row-title">${typeIcon(n.type, 13)}<span>${esc(n.title)}</span><span class="status-badge stale">陈旧</span></div>
            <div class="panel-row-sub">${esc(n.tldr || n.id)} · 上次核实：${esc(n.last_verified || '未记录')}</div>
          </a>
          <button type="button" class="action-btn" data-verify-cmd="/byteworker update ${esc(n.id)} ">复制核实更新指令</button>
        </div>
      </li>`).join('')}</ul></div>` : '<div class="panel-box"><div class="empty-state">当前没有处于 stale 状态的节点</div></div>'}
    </section>
  </div>`;

  document.getElementById('btn-rescan-health')?.addEventListener('click', () => {
    showToast('已触发重新扫描');
    renderHealthView(state, D, callbacks);
  });
  document.getElementById('btn-copy-doctor')?.addEventListener('click', () =>
    onCopyText('/byteworker doctor', '已复制 doctor 检查指令，可发送给 AI 助手'));
  D.readerBody.querySelectorAll('[data-verify-cmd]').forEach((btn) => {
    btn.addEventListener('click', () => onCopyText(btn.dataset.verifyCmd, '已复制节点更新指令'));
  });
}

// ---- 5. Embedded Dreaming Run & Diagnosis Console (#dreaming) ---
const DIAG_LABELS = {
  request: '宿主已唤醒', preflight: '启动检查', scheduler: '调度决定',
  job_decision: '任务决定', started: '已开始', success: '成功', failed: '失败',
  disabled: '未启用', idle: '本轮未领取', busy: '已有任务运行', leased: '已领取',
  not_due: '未到期或本期已完成', waiting_for_user: '等待用户处理', backoff: '等待重试',
  blocked_by_dependency: '等待上游任务', selected: '本轮已领取', due: '已到期',
  running: '运行中', interrupted: '租约已过期', delivered: '已送达',
  pending: '待投递', not_recorded: '没有投递记录',
  WAKE_NOT_OBSERVED: '未观察到宿主定时唤醒（请检查桌面客户端定时任务状态）',
  WAKE_LINK_NOT_RECORDED: '缺少与本次运行关联的宿主唤醒记录',
  RUN_STATE_WITHOUT_MATCHING_LOG: '有任务状态，但缺少对应的运行日志',
  SCHEDULER_STATE_UNAVAILABLE: '无法读取调度状态',
};
const diagLabel = (v) => DIAG_LABELS[v] || v || '未知';

export async function renderDreamingConsoleView(state, D, callbacks) {
  const { showToast, openSettings } = callbacks;
  const standaloneHref = withTokenHref('/app/dreaming-debug.html');

  D.readerBody.innerHTML = `<div class="workbench-inner">
    <header class="wb-header">
      <div>
        <div class="wb-kicker">DREAMING RUNTIME OBSERVABILITY</div>
        <h1 class="wb-title">Dreaming 后台运行与调度观测</h1>
        <div class="wb-sub">诊断宿主定时唤醒、任务阶段耗时、证据批次与自动化简报产物</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" class="action-btn" id="drm-open-settings">${icon('gear', 12)} Dreaming 设置</button>
        <a class="action-btn" href="${esc(standaloneHref)}" target="_blank" rel="noopener">${icon('external', 12)} 独立调试页</a>
        <button type="button" class="action-btn primary" id="drm-refresh">${icon('refresh', 12)} 刷新日志</button>
      </div>
    </header>

    <section class="panel-box" style="margin-bottom:18px">
      <div class="panel-box-head">
        <span>最近宿主唤醒与调度诊断</span>
        <div style="display:flex;gap:6px">
          <button type="button" class="action-btn" id="drm-wake-bundle" disabled>导出唤醒诊断包</button>
        </div>
      </div>
      <div id="drm-diag-body" style="padding:12px 15px;font-size:12.5px;color:var(--ink-2)">正在读取调度轨迹…</div>
    </section>

    <div class="split-view" style="grid-template-columns: 340px minmax(0, 1fr)">
      <div class="panel-box">
        <div class="panel-box-head"><span>运行记录</span><span id="drm-run-count" class="updated">…</span></div>
        <div id="drm-run-list" style="max-height:64vh;overflow-y:auto"></div>
      </div>
      <div class="panel-box">
        <div class="panel-box-head">
          <span>运行详情与产物审计</span>
          <button type="button" class="action-btn" id="drm-run-bundle" disabled>导出运行诊断包</button>
        </div>
        <div id="drm-run-detail" style="padding:16px;max-height:64vh;overflow-y:auto">
          <div class="empty-state">选择左侧运行记录查看阶段时间线</div>
        </div>
      </div>
    </div>
  </div>`;

  document.getElementById('drm-open-settings')?.addEventListener('click', () => openSettings('dreaming'));
  document.getElementById('drm-refresh')?.addEventListener('click', () => renderDreamingConsoleView(state, D, callbacks));

  let activeTickId = '';
  let selectedRunId = state.selectedDreamingRunId || '';

  // Load Diagnosis & Runs in parallel
  try {
    const [diag, runsPayload] = await Promise.all([
      fetchDreamingDiagnosis().catch((e) => ({ error: e.message })),
      fetchDreamingRuns({ limit: 100 }),
    ]);
    if (state.route?.view !== 'dreaming') return;

    const diagBox = document.getElementById('drm-diag-body');
    if (diag.error) {
      diagBox.textContent = diag.error;
    } else {
      activeTickId = diag.tick?.run_id || '';
      const wakeBtn = document.getElementById('drm-wake-bundle');
      if (wakeBtn) wakeBtn.disabled = !activeTickId;
      const gaps = (diag.diagnostic_gaps || []).map((g) => `<div style="color:var(--sig-warn);margin-bottom:4px">• ${esc(diagLabel(g))}</div>`).join('');
      const jobs = Object.entries(diag.jobs || {}).map(([name, j]) =>
        `<span class="tag">${esc(name)}: ${esc(diagLabel(j.status))}</span>`
      ).join(' ');
      diagBox.innerHTML = `${gaps || '<div>宿主唤醒链路记录正常。</div>'}
        ${activeTickId ? `<div class="settings-muted" style="margin-top:4px">最近唤醒编号：<code class="mono">${esc(activeTickId)}</code></div>` : ''}
        ${jobs ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">${jobs}</div>` : ''}`;
    }

    const runs = runsPayload.runs || [];
    document.getElementById('drm-run-count').textContent = `${runs.length} 条`;
    const listEl = document.getElementById('drm-run-list');

    const renderList = () => {
      if (!runs.length) {
        listEl.innerHTML = '<div class="empty-state">暂无 Dreaming 运行记录</div>';
        return;
      }
      listEl.innerHTML = `<ul class="panel-list">${runs.map((r) => {
        const stCls = r.status === 'success' ? 'current' : r.status === 'failed' ? 'stale' : 'superseded';
        return `<li>
          <button type="button" class="panel-row" data-drm-run="${esc(r.run_id)}" style="${r.run_id === selectedRunId ? 'background:var(--bg-active)' : ''}">
            <div class="panel-row-main">
              <div class="panel-row-title"><span>${esc(r.job)}</span><span class="status-badge ${stCls}">${esc(r.status)}</span></div>
              <div class="panel-row-sub mono">${esc(r.period || '')} · ${esc((r.started_at || '').slice(5, 19).replace('T', ' '))}</div>
            </div>
          </button>
        </li>`;
      }).join('')}</ul>`;
      listEl.querySelectorAll('[data-drm-run]').forEach((btn) => {
        btn.addEventListener('click', () => inspectSelectedRun(btn.dataset.drmRun));
      });
    };

    const inspectSelectedRun = async (runId) => {
      selectedRunId = runId;
      state.selectedDreamingRunId = runId;
      renderList();
      const bundleBtn = document.getElementById('drm-run-bundle');
      if (bundleBtn) bundleBtn.disabled = !/^DR-[a-f0-9]{32}$/.test(runId);
      const detailEl = document.getElementById('drm-run-detail');
      detailEl.innerHTML = '<div class="settings-muted">加载运行详情…</div>';
      try {
        const detail = await fetchDreamingRunDetail(runId);
        const events = detail.events || [];
        const brief = detail.summary?.brief || detail.summary?.summary || '';
        const htmlUrl = detail.result?.html_url ? withTokenHref(detail.result.html_url) : '';
        detailEl.innerHTML = `
          <div style="margin-bottom:12px">
            <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
              <strong style="font-size:15px">${esc(events[0]?.job || runId)}</strong>
              <code class="mono settings-muted">${esc(runId)}</code>
            </div>
            ${brief ? `<div class="reader-tldr" style="margin:8px 0">${esc(brief)}</div>` : ''}
            ${htmlUrl ? `<a class="action-btn primary" href="${esc(htmlUrl)}" target="_blank" rel="noopener">${icon('external', 12)} 打开本轮 HTML 报告</a>` : ''}
          </div>
          <div class="rail-h"><span>事件时间线 (${events.length})</span></div>
          <ul class="sx-tl">${events.map((ev) => `<li class="sx-tl-row">
            <div class="sx-tl-rail"><div class="sx-tl-dot"></div></div>
            <div class="sx-tl-content">
              <div class="sx-tl-meta"><span class="sx-tl-d1">${esc(ev.event || ev.stage)}</span><span class="sx-tl-d2">${esc((ev.timestamp || '').slice(11, 19))} · ${esc(ev.status || '')}</span></div>
              ${ev.error_code ? `<div style="color:var(--sig-danger);font-size:12px" class="mono">${esc(ev.error_code)}</div>` : ''}
            </div>
          </li>`).join('')}</ul>`;
      } catch (err) {
        detailEl.innerHTML = `<div class="err">${esc(err.message)}</div>`;
      }
    };

    renderList();
    if (!selectedRunId && runs.length) {
      inspectSelectedRun(runs[0].run_id);
    } else if (selectedRunId) {
      inspectSelectedRun(selectedRunId);
    }

    const downloadBundle = async (id) => {
      if (!id) return;
      try {
        const blob = await requestDreamingFeedback(id, 'bundle');
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `byteworker-${id}.zip`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        showToast('已导出技术诊断包');
      } catch (err) {
        showToast(`导出失败：${err.message}`);
      }
    };
    document.getElementById('drm-wake-bundle')?.addEventListener('click', () => downloadBundle(activeTickId));
    document.getElementById('drm-run-bundle')?.addEventListener('click', () => downloadBundle(selectedRunId));
  } catch (e) {
    D.readerBody.innerHTML = `<div class="err"><strong>读取 Dreaming 运行状态失败</strong><br>${esc(e.message)}</div>`;
  }
}
