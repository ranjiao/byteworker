// Collapsible Right Inspector Rail:
// 1. 关联 (Relations): Directional Upstream/Downstream flow + categorized neighbor cards + tag peers
// 2. 大纲 (Outline): Section TOC jump list + concise metadata + Read-Write Agent Command Bridge
// 3. 溯源 (Provenance): Instant source cards from SQLite index + Inline Side-by-Side Raw Snapshot Reader

import {
  esc,
  icon,
  typeIcon,
  relTime,
  TYPE_ORDER,
  TYPE_LABEL,
  STATUS_LABEL,
} from './constants.js';
import { fetchKbText, parseFM } from './api.js';
import { getMarkdownRenderer } from './structured-doc.js';

export function renderInspector(state, D, callbacks) {
  const { onNavigateNode, onNavigateRaw, onCopyText } = callbacks;
  const route = state.route;

  document.querySelectorAll('.rail-tab').forEach((el) => {
    el.classList.toggle('on', el.dataset.rail === state.rail);
  });

  if (!route || route.view !== 'node' || !state.byId[route.id]) {
    D.railGraphCount.textContent = '0';
    D.railScroll.innerHTML = `<div class="empty-state">
      <div style="margin-bottom:6px">${icon('sidebarRight', 18)}</div>
      <div>打开任一知识节点即可查看关联网络、章节大纲与原文归档对照。</div>
    </div>`;
    return;
  }

  const node = state.byId[route.id];
  const fwd = (node.links || []).filter((id) => state.byId[id]);
  const back = (node.backlinks || []).filter((id) => state.byId[id]);
  D.railGraphCount.textContent = String(fwd.length + back.length);

  if (state.rail === 'relations') {
    renderRelationsTab(node, fwd, back, state, D, onNavigateNode);
  } else if (state.rail === 'outline') {
    renderOutlineTab(node, state, D, onCopyText);
  } else {
    renderProvenanceTab(node, state, D, onNavigateRaw);
  }
}

function renderRelationsTab(node, fwd, back, state, D, onNavigateNode) {
  const pill = (id) => {
    const target = state.byId[id];
    if (!target) return '';
    return `<button type="button" class="rel-pill" data-rel-id="${esc(id)}" title="${esc(target.title)}">
      ${typeIcon(target.type, 11)}<span>${esc(target.title)}</span>
    </button>`;
  };

  // Directional Swimlane Flow (Upstream mentions -> Current Node -> Outbound links)
  let html = `<div class="rail-h"><span>方向关系流</span><span>${back.length} 入 · ${fwd.length} 出</span></div>
    <div class="rel-flow">
      <div class="rel-lane-label"><span>← 上游提及 / 引用此节点</span><span>${back.length}</span></div>
      ${back.length
        ? `<div class="rel-pills">${back.slice(0, 8).map(pill).join('')}${back.length > 8 ? `<span class="settings-muted">+${back.length - 8}</span>` : ''}</div>`
        : '<div class="settings-muted">暂无上游提及</div>'}
      <div class="rel-focus-node">${typeIcon(node.type, 13)}<span>${esc(node.title)}</span></div>
      <div class="rel-lane-label"><span>→ 引向关联实体</span><span>${fwd.length}</span></div>
      ${fwd.length
        ? `<div class="rel-pills">${fwd.slice(0, 8).map(pill).join('')}${fwd.length > 8 ? `<span class="settings-muted">+${fwd.length - 8}</span>` : ''}</div>`
        : '<div class="settings-muted">暂无出向链接</div>'}
    </div>`;

  const cardRow = (id, dirBadge) => {
    const x = state.byId[id];
    if (!x) return '';
    const st = x.status && x.status !== 'current' && x.status !== 'effective'
      ? `<span class="status-badge ${esc(x.status)}">${esc(STATUS_LABEL[x.status] || x.status)}</span>`
      : '';
    return `<button type="button" class="rail-card" data-rel-id="${esc(id)}">
      <div class="rail-card-top">
        ${typeIcon(x.type, 12)}
        <span class="rail-card-title">${esc(x.title)}</span>
        ${st}
        <span class="updated">${esc(dirBadge)}</span>
      </div>
      ${x.tldr ? `<div class="rail-card-tldr">${esc(x.tldr)}</div>` : ''}
    </button>`;
  };

  const allNeighborMap = new Map();
  for (const id of fwd) allNeighborMap.set(id, '引向 →');
  for (const id of back) {
    allNeighborMap.set(id, allNeighborMap.has(id) ? '双向 ↔' : '← 提及');
  }

  if (allNeighborMap.size) {
    const byType = {};
    for (const [id, badge] of allNeighborMap.entries()) {
      const t = state.byId[id]?.type;
      if (!t) continue;
      (byType[t] = byType[t] || []).push([id, badge]);
    }
    for (const t of TYPE_ORDER) {
      if (!byType[t]) continue;
      html += `<div class="rail-h"><span>${TYPE_LABEL[t]}</span><span>${byType[t].length}</span></div>
        <div class="rail-group">${byType[t].map(([id, badge]) => cardRow(id, badge)).join('')}</div>`;
    }
  }

  // Same-tag peers
  const nodeTags = new Set(node.tags || []);
  if (nodeTags.size) {
    const excluded = new Set([node.id, ...fwd, ...back]);
    const peers = state.nodes
      .filter((x) => !excluded.has(x.id) && (x.tags || []).some((tag) => nodeTags.has(tag)))
      .slice(0, 5);
    if (peers.length) {
      html += `<div class="rail-h"><span>同标签相关</span><span>${peers.length}</span></div>
        <div class="rail-group">${peers.map((p) => cardRow(p.id, '#tag')).join('')}</div>`;
    }
  }

  D.railScroll.innerHTML = html;
  D.railScroll.querySelectorAll('[data-rel-id]').forEach((btn) => {
    btn.addEventListener('click', () => onNavigateNode(btn.dataset.relId));
  });
}

function renderOutlineTab(node, state, D, onCopyText) {
  const outline = state.currentOutline || [];
  let html = `<div class="rail-h"><span>章节大纲</span><span>${outline.length} 节</span></div>`;
  if (outline.length) {
    html += `<div class="toc-list">${outline.map((sec) =>
      `<button type="button" class="toc-item" data-toc-id="${esc(sec.id)}">
        <span>${esc(sec.title)}</span>
      </button>`
    ).join('')}</div>`;
  } else {
    html += '<div class="settings-muted">此节点无二级章节。</div>';
  }

  html += `<div class="rail-h"><span>节点元数据</span></div>
    <div class="rail-card" style="cursor:default">
      <div class="settings-muted">标识符：<code class="mono" style="color:var(--ink)">${esc(node.id)}</code></div>
      <div class="settings-muted">文件路径：<code class="mono">${esc(node.path || '')}</code></div>
      ${node.created ? `<div class="settings-muted">创建日期：<span class="mono">${esc(node.created)}</span></div>` : ''}
      ${node.updated ? `<div class="settings-muted">最近更新：<span class="mono">${esc(node.updated)}</span> (${esc(relTime(node.updated))})</div>` : ''}
      ${node.last_verified ? `<div class="settings-muted">上次核实：<span class="mono">${esc(node.last_verified)}</span> (${esc(relTime(node.last_verified))})</div>` : ''}
    </div>`;

  // Read-Write Agent Bridge
  const updateCmd = `/byteworker update ${node.id} `;
  const searchCmd = `/byteworker search ${node.title} 最新进展与依据`;
  html += `<div class="rail-h"><span>Agent 协作桥接</span></div>
    <div class="agent-bridge">
      <button type="button" class="bridge-btn" data-copy-val="${esc(updateCmd)}" data-copy-msg="已复制节点更新指令，可粘贴给 AI 助手">
        <span>${icon('terminal', 12)} 复制更新指令</span><code>update</code>
      </button>
      <button type="button" class="bridge-btn" data-copy-val="${esc(searchCmd)}" data-copy-msg="已复制追问指令，可粘贴给 AI 助手">
        <span>${icon('search', 12)} 复制深度追问指令</span><code>search</code>
      </button>
      <button type="button" class="bridge-btn" data-copy-val="${esc(node.id)}" data-copy-msg="已复制节点 ID: ${esc(node.id)}">
        <span>${icon('copy', 12)} 复制节点 ID</span><code>${esc(node.id)}</code>
      </button>
    </div>`;

  D.railScroll.innerHTML = html;
  D.railScroll.querySelectorAll('[data-toc-id]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = document.getElementById(btn.dataset.tocId);
      if (!target) return;
      if (target.tagName === 'DETAILS') target.open = true;
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });
  D.railScroll.querySelectorAll('[data-copy-val]').forEach((btn) => {
    btn.addEventListener('click', () => onCopyText(btn.dataset.copyVal, btn.dataset.copyMsg));
  });
}

async function renderProvenanceTab(node, state, D, onNavigateRaw) {
  const sources = node.sources || [];
  const activeRaw = state.inspectorRawId || '';
  let html = `<div class="rail-h"><span>原始出处与快照</span><span>${sources.length}</span></div>`;

  if (!sources.length) {
    html += `<div class="settings-muted">此节点未登记 sources（如个人思考节点）。</div>`;
    D.railScroll.innerHTML = html;
    return;
  }

  html += `<div class="rail-group">${sources.map((src) => {
    const isUrl = /^https?:\/\//i.test(src);
    const rawMeta = state.raws[src] || null;
    const title = rawMeta?.title || src;
    const url = isUrl ? src : (rawMeta?.source_url || '');
    const rawPath = rawMeta?.path || (/^raw-/.test(src) ? `raw_data/${src.replace(/^raw-/, '')}.md` : '');
    const metaParts = [
      rawMeta?.source_type || (isUrl ? '外部链接' : ''),
      rawMeta?.source_time ? `原文 ${rawMeta.source_time}` : '',
      rawMeta?.ingested ? `收录 ${rawMeta.ingested.slice(0, 10)}` : '',
      rawMeta?.revision ? `版本 ${rawMeta.revision}` : '',
    ].filter(Boolean).join(' · ');

    return `<div class="rail-card ${activeRaw && activeRaw === src ? 'active-source' : ''}" style="cursor:default">
      <div class="rail-card-top">
        ${icon('book', 12)}
        <span class="rail-card-title" title="${esc(title)}">${esc(title)}</span>
      </div>
      <div class="rail-card-tldr mono">${esc(src)}${metaParts ? `<br>${esc(metaParts)}` : ''}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">
        ${rawPath ? `<button type="button" class="action-btn" data-preview-raw="${esc(src)}" data-raw-path="${esc(rawPath)}">${activeRaw === src ? '收起快照预览' : '在侧栏对照快照'}</button>` : ''}
        ${rawPath ? `<button type="button" class="action-btn" data-full-raw="${esc(rawPath)}" data-raw-label="${esc(title)}">全宽阅读</button>` : ''}
        ${url ? `<a class="action-btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">原文 ↗</a>` : ''}
      </div>
    </div>`;
  }).join('')}</div>
  <div id="inspector-raw-preview"></div>`;

  D.railScroll.innerHTML = html;

  D.railScroll.querySelectorAll('[data-preview-raw]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const rawId = btn.dataset.previewRaw;
      state.inspectorRawId = state.inspectorRawId === rawId ? '' : rawId;
      renderProvenanceTab(node, state, D, onNavigateRaw);
    });
  });

  D.railScroll.querySelectorAll('[data-full-raw]').forEach((btn) => {
    btn.addEventListener('click', () => {
      onNavigateRaw(btn.dataset.fullRaw, btn.dataset.rawLabel);
    });
  });

  if (activeRaw) {
    const rawMeta = state.raws[activeRaw];
    const rawPath = rawMeta?.path || (/^raw-/.test(activeRaw) ? `raw_data/${activeRaw.replace(/^raw-/, '')}.md` : '');
    const box = document.getElementById('inspector-raw-preview');
    if (rawPath && box) {
      box.innerHTML = `<div class="raw-preview-box">
        <div class="raw-preview-head"><span>快照对照 · ${esc(activeRaw)}</span><span>加载中…</span></div>
      </div>`;
      try {
        const text = await fetchKbText(rawPath, state.reloadToken);
        if (state.inspectorRawId !== activeRaw) return;
        const { body } = parseFM(text);
        const md = getMarkdownRenderer();
        box.innerHTML = `<div class="raw-preview-box">
          <div class="raw-preview-head">
            <span>快照对照 · ${esc(rawMeta?.title || activeRaw)}</span>
            <button type="button" id="close-raw-preview" title="关闭预览">${icon('x', 12)}</button>
          </div>
          <div class="raw-preview-body prose">${md.render(body)}</div>
        </div>`;
        document.getElementById('close-raw-preview')?.addEventListener('click', () => {
          state.inspectorRawId = '';
          renderProvenanceTab(node, state, D, onNavigateRaw);
        });
      } catch (e) {
        if (box) {
          box.innerHTML = `<div class="err" style="margin:10px 0">${esc(e.message)}</div>`;
        }
      }
    }
  }
}
