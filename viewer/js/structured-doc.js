// Structured node & document renderer:
// - Type-specific Entity Dossier Headers (Decision supersession chain, Person directory card, Project snapshot)
// - Hides empty sections & Agent template hints by default (with on-demand toggle)
// - Extracts [E1] / [S1] evidence records for instant Hover/Click Citation Popover & side-by-side raw preview

import {
  esc,
  icon,
  typeIcon,
  relTime,
  ID_RE,
  TYPE_LABEL,
  STATUS_LABEL,
  kbArchiveHref,
} from './constants.js';
import { getApiToken } from './api.js';

let mdInstance = null;

export function getMarkdownRenderer() {
  if (mdInstance) return mdInstance;
  const factory = globalThis.markdownit || globalThis.window?.markdownit;
  if (!factory) {
    throw new Error('markdown-it 未加载');
  }
  const md = factory({ html: false, linkify: true, typographer: false });
  md.block.ruler.before('html_block', 'template_hint', (parser, start, end, silent) => {
    const opening = parser.bMarks[start] + parser.tShift[start];
    if (parser.sCount[start] - parser.blkIndent >= 4 || !parser.src.startsWith('<!--', opening)) return false;
    for (let line = start; line < end; line++) {
      if (parser.sCount[line] < parser.blkIndent && !parser.isEmpty(line)) return false;
      const from = line === start ? opening + 4 : parser.bMarks[line];
      const tail = parser.src.slice(from, parser.eMarks[line]);
      const close = tail.indexOf('-->');
      if (close < 0) continue;
      if (tail.slice(close + 3).trim()) return false;
      if (silent) return true;
      parser.line = line + 1;
      const token = parser.push('template_hint', '', 0);
      token.map = [start, parser.line];
      const source = parser.getLines(start, parser.line, parser.blkIndent, false).trim();
      token.content = source.slice(4, -3).trim();
      return true;
    }
    return false;
  }, { alt: ['paragraph', 'reference', 'blockquote'] });
  md.renderer.rules.template_hint = (tokens, i) => templateHintHTML(tokens[i].content);
  mdInstance = md;
  return md;
}

export function templateHintHTML(content) {
  if (!content) return '';
  return `<aside class="template-hint">${esc(content)}</aside>\n`;
}

function stripWiki(s) {
  return String(s == null ? '' : s).replace(/\[\[([^\]]+)\]\]/g, '$1');
}

// Parse both [E1]: <url> link defs AND ## 证据 markdown table rows into a rich map!
export function parseDocumentEvidence(body, rawsMap = {}) {
  const map = new Map();
  const text = String(body || '');
  const linkDefs = {};
  const defRe = /^\[((?:E|S)[1-9][0-9]*)\]:\s*(?:<([^>]+)>|(\S+))\s*$/gm;
  let m;
  while ((m = defRe.exec(text)) !== null) {
    linkDefs[m[1]] = m[2] || m[3] || '';
  }

  for (const line of text.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
      const cells = trimmed.slice(1, -1).split(/(?<!\\)\|/).map((c) => c.replace(/\\\|/g, '|').trim());
      const head = cells[0].replace(/\*/g, '').trim();
      const em = head.match(/^\[?(E[1-9][0-9]*)\]?$/);
      if (em && cells.length >= 3) {
        const label = em[1];
        const rawCell = cells[1].replace(/`/g, '').trim();
        const rawLinkMatch = rawCell.match(/\[([^\]]+)\]\(([^)]+)\)/);
        const rawId = (rawLinkMatch ? rawLinkMatch[1] : rawCell).trim();
        const rawMeta = rawsMap[rawId] || null;
        const externalUrl = linkDefs[label] || rawMeta?.source_url || '';
        map.set(label, {
          label,
          rawId: /^raw-/.test(rawId) ? rawId : (rawMeta?.raw_id || ''),
          sourceLabel: rawMeta?.title || rawId || '原始来源',
          locator: cells[2] || '',
          sourceTime: cells[3] || rawMeta?.source_time || '',
          ingested: cells[4] || rawMeta?.ingested || '',
          confidence: cells[5] || '',
          url: /^https?:\/\//i.test(externalUrl) ? externalUrl : '',
          rawPath: rawMeta?.path || (/^raw-/.test(rawId) ? `raw_data/${rawId.replace(/^raw-/, '')}.md` : ''),
        });
      }
    } else {
      // Also support report-style `- [S1] [Title](<url>) · 原文时间 ...`
      const sm = trimmed.match(/^[-*]\s+\[(S[1-9][0-9]*)\]\s+(.+)$/);
      if (sm) {
        const label = sm[1];
        const rest = sm[2];
        const linkMatch = rest.match(/^\[([^\]]+)\]\(<?(https?:\/\/[^>\s)]+)>?\)/);
        const rawMatch = rest.match(/\b(raw-[\w.-]+)\b/);
        const rawId = rawMatch ? rawMatch[1] : '';
        const rawMeta = rawId ? rawsMap[rawId] : null;
        map.set(label, {
          label,
          rawId,
          sourceLabel: linkMatch ? linkMatch[1] : (rawMeta?.title || rest.split('·')[0].trim()),
          locator: rest,
          sourceTime: rawMeta?.source_time || '',
          ingested: rawMeta?.ingested || '',
          confidence: rest.includes('置信度 高') ? '高' : '中',
          url: linkMatch ? linkMatch[2] : (linkDefs[label] || rawMeta?.source_url || ''),
          rawPath: rawMeta?.path || '',
        });
      }
    }
  }

  for (const [label, url] of Object.entries(linkDefs)) {
    if (!map.has(label)) {
      map.set(label, {
        label,
        rawId: '',
        sourceLabel: '关联证据链接',
        locator: url,
        sourceTime: '',
        ingested: '',
        confidence: '',
        url: /^https?:\/\//i.test(url) ? url : '',
        rawPath: '',
      });
    }
  }
  return map;
}

export function nodeLinkHTML(id, byId) {
  const n = byId[id];
  if (!n) return `<span class="nodelink broken">${esc(id)}</span>`;
  return `<a class="nodelink" href="#node/${encodeURIComponent(n.id)}" data-node-id="${esc(n.id)}">${typeIcon(n.type, 12)}<span>${esc(n.title)}</span></a>`;
}

export function detectSectionKind(title) {
  const t = title || '';
  if (/^证据$/.test(t)) return 'evidence';
  if (/思路与视角|视角与思路|观点与思路/.test(t)) return 'perspective';
  if (/未摄取依赖|关联来源|关联文档与会议/.test(t)) return 'dependencies';
  if (/基本信息|事件信息|来源|对接方式/.test(t)) return 'info';
  if (/协作历史|关键进展|关键交互/.test(t)) return 'timeline';
  if (/参与方立场|立场|动机|利益/.test(t)) return 'stance';
  if (/待办/.test(t)) return 'todos';
  if (/关联节点|相关节点|衍生与关联/.test(t)) return 'noderefs';
  if (/^议程|议程与讨论/.test(t)) return 'agenda';
  if (/^目标|^决定了什么/.test(t)) return 'goals';
  if (/当前状态/.test(t)) return 'status';
  if (/^成员|关键成员|决策人|相关方/.test(t)) return 'members';
  if (/^结论/.test(t)) return 'conclusions';
  if (/踩坑|注意事项/.test(t)) return 'warnings';
  if (/规范|流程|how-to/i.test(t)) return 'rules';
  if (/可借鉴/.test(t)) return 'takeaways';
  if (/核心观点|关键策略|关键知识点/.test(t)) return 'keypoints';
  if (/理由|背景/.test(t)) return 'rationale';
  if (/影响范围/.test(t)) return 'impact';
  if (/^风险|^问题/.test(t)) return 'risks';
  if (/偏好|风格/.test(t)) return 'prefs';
  if (/^历史/.test(t)) return 'history';
  if (/负责什么/.test(t)) return 'responsibilities';
  return 'default';
}

export function sxSlug(s) {
  return String(s || '').replace(/[^\w\u4e00-\u9fa5]+/g, '-').toLowerCase();
}

function sxBullets(lines) {
  const items = [];
  let cur = null;
  for (const line of lines) {
    if (/^[-*]\s+/.test(line)) {
      if (cur !== null) items.push(cur);
      cur = line.replace(/^[-*]\s+/, '');
    } else if (cur !== null && /^\s{2,}\S/.test(line)) {
      cur += '\n' + line.replace(/^\s+/, '');
    }
  }
  if (cur !== null) items.push(cur);
  return items;
}

function sxOrdered(lines) {
  const items = [];
  for (const line of lines) {
    const m = line.match(/^\d+\.\s+(.+)$/);
    if (m) items.push(m[1]);
  }
  return items;
}

function sxExtractIds(text) {
  const ids = [];
  let m;
  const wre = /\[\[([^\]]+)\]\]/g;
  while ((m = wre.exec(text)) !== null) ids.push(m[1]);
  if (!ids.length) {
    const bre = new RegExp(ID_RE.source, 'g');
    while ((m = bre.exec(text)) !== null) ids.push(m[0]);
  }
  return ids;
}

export function parseStructuredSections(body) {
  const md = getMarkdownRenderer();
  const blocks = new Map();
  if (body.includes('<!--') || body.includes('```')) {
    for (const token of md.parse(body, {})) {
      if (token.level === 0 && ['template_hint', 'fence', 'code_block'].includes(token.type)) {
        blocks.set(token.map[0], token);
      }
    }
  }
  const lines = body.split(/\r\n?|\n/);
  const sections = [];
  const leadingLines = [];
  let cur = null;
  for (let i = 0; i < lines.length; i++) {
    const block = blocks.get(i);
    if (block) {
      if (block.type === 'template_hint') {
        if (cur) cur.hints.push(block.content);
      } else if (cur) {
        for (let j = i; j < block.map[1]; j++) cur.lines.push(lines[j]);
        if (block.content.includes('<!--')) cur.hasCodeExample = true;
      } else {
        for (let j = i; j < block.map[1]; j++) leadingLines.push(lines[j]);
      }
      i = block.map[1] - 1;
      continue;
    }
    const line = lines[i];
    // Strip top H1 & > **TL;DR:** from leading lines since header renders them cleanly
    if (!cur && (/^#\s+/.test(line) || /^>\s*\*\*TL;DR:\*\*/i.test(line))) {
      continue;
    }
    const h = line.match(/^##\s+(.+)$/);
    if (h) {
      if (cur) sections.push(cur);
      cur = { title: h[1].trim(), lines: [], hints: [] };
      continue;
    }
    if (cur) cur.lines.push(line);
    else leadingLines.push(line);
  }
  if (cur) sections.push(cur);
  return { sections, leadingLines };
}

export function renderEntityDossierHeader(node, fm, sections, state) {
  const parts = [];
  const byId = state.byId || {};

  // 1. Decision Supersession Chain Banners
  const supersededBy = fm.superseded_by || node.superseded_by || '';
  if (supersededBy) {
    parts.push(`<div class="supersede-banner warn">
      <div class="supersede-banner-left">
        ${icon('warn', 14)}
        <span><strong>此决策已被取代</strong> — 请以最新生效决策为准：</span>
        ${byId[supersededBy] ? nodeLinkHTML(supersededBy, byId) : `<code>${esc(supersededBy)}</code>`}
      </div>
    </div>`);
  }
  const supersedesList = node.supersedes || [];
  if (supersedesList.length) {
    parts.push(`<div class="supersede-banner lineage">
      <div class="supersede-banner-left">
        ${icon('refresh', 13)}
        <span>演进自历史决策：</span>
        ${supersedesList.map((oldId) => nodeLinkHTML(oldId, byId)).join(' ')}
      </div>
    </div>`);
  }

  // 2. Person Contact & Directory Dossier Grid
  if (node.type === 'person') {
    const meta = node.meta || {};
    const dept = fm.department_path || meta.department_path || '';
    const feishuId = fm.feishu_id || meta.feishu_id || '';
    const email = fm.enterprise_email || meta.enterprise_email || '';
    const dirVerified = fm.directory_verified_at || meta.directory_verified_at || '';
    const cells = [];
    if (dept) cells.push(['所属部门', esc(dept)]);
    if (feishuId) cells.push(['飞书 ID', `<span class="mono">${esc(feishuId)}</span>`]);
    if (email) cells.push(['企业邮箱', `<span class="mono">${esc(email)}</span>`]);
    if (dirVerified) cells.push(['通讯录核验', `<span class="mono">${esc(dirVerified.slice(0, 10))}</span>`]);
    const linkedProjects = [...new Set([...(node.links || []), ...(node.backlinks || [])])]
      .filter((id) => byId[id]?.type === 'project').length;
    if (linkedProjects) cells.push(['关联项目', `${linkedProjects} 个专项`]);
    if (cells.length) {
      parts.push(`<div class="dossier-grid">${cells.map(([k, v]) =>
        `<div class="dossier-cell"><div class="dossier-k">${k}</div><div class="dossier-v" title="${esc(v.replace(/<[^>]+>/g, ''))}">${v}</div></div>`
      ).join('')}</div>`);
    }
  }

  // 3. Project Operational Snapshot Strip
  if (node.type === 'project') {
    const issueCount = sections
      .filter((s) => /^问题$/.test(s.title))
      .reduce((acc, s) => acc + sxBullets(s.lines).length, 0);
    const riskCount = sections
      .filter((s) => /^风险$/.test(s.title))
      .reduce((acc, s) => acc + sxBullets(s.lines).length, 0);
    const progressItems = sections
      .filter((s) => /关键进展/.test(s.title))
      .flatMap((s) => sxBullets(s.lines));
    const latestDateMatch = progressItems[0]?.match(/(\d{4}-\d{2}-\d{2})/);
    const peopleCount = [...new Set([...(node.links || []), ...(node.backlinks || [])])]
      .filter((id) => byId[id]?.type === 'person').length;
    const decisionsCount = [...new Set([...(node.links || []), ...(node.backlinks || [])])]
      .filter((id) => byId[id]?.type === 'decision').length;

    const cells = [
      ['阻塞 / 问题', issueCount ? `${issueCount} 项待解` : '无活跃问题', issueCount ? 'danger' : ''],
      ['潜在风险', riskCount ? `${riskCount} 项风险` : '未登记风险', riskCount ? 'warn' : ''],
      ['关联决策 / 人员', `${decisionsCount} 决策 · ${peopleCount} 成员`, ''],
      ['最近进展记录', latestDateMatch ? latestDateMatch[1] : (node.updated || node.last_verified || '—'), ''],
    ];
    parts.push(`<div class="dossier-grid">${cells.map(([k, v, cls]) =>
      `<div class="dossier-cell"><div class="dossier-k">${k}</div><div class="dossier-v ${cls}">${esc(v)}</div></div>`
    ).join('')}</div>`);
  }

  return parts.join('');
}

export function renderStructuredBody(body, { byId = {}, showEmptySlots = false } = {}) {
  const md = getMarkdownRenderer();
  const { sections, leadingLines } = parseStructuredSections(body);

  const sxInline = (text) => {
    const normalized = stripWiki(text).replace(
      /(https?:\/\/[^\s<>\]]+?)([。；，！？、])(?=$|\s)/g,
      '[$1](<$1>)$2'
    );
    return md.renderInline(normalized);
  };

  const sxProse = (lines) => {
    const txt = stripWiki(lines.join('\n').trim());
    if (!txt) return '';
    return `<div class="sx-prose prose">${md.render(txt)}</div>`;
  };

  const maybeNodeLink = (text) => {
    const t = String(text || '').trim().replace(/^\[\[|\]\]$/g, '').replace(/^`|`$/g, '');
    return byId[t] ? nodeLinkHTML(t, byId) : sxInline(t);
  };

  if (!sections.length) {
    const cleanLead = stripWiki(leadingLines.join('\n').trim());
    return {
      html: `<div class="prose">${md.render(cleanLead || stripWiki(body))}</div>`,
      outline: [],
      hiddenEmptyCount: 0,
    };
  }

  const outline = [];
  let hiddenEmptyCount = 0;
  const renderedBlocks = [];

  const cleanLeading = stripWiki(leadingLines.join('\n').trim());
  if (cleanLeading) {
    renderedBlocks.push(`<div class="prose" style="margin-bottom:18px">${md.render(cleanLeading)}</div>`);
  }

  for (const s of sections) {
    const kind = detectSectionKind(s.title);
    // Strip link reference definitions [E1]: <...> when checking if a section has visible prose
    const visibleLines = s.lines.filter((line) => !/^\[(?:E|S)\d+\]:\s*/.test(line.trim()));
    const hasContent = visibleLines.some((line) => line.trim().length > 0);

    if (!hasContent) {
      if (!showEmptySlots) {
        hiddenEmptyCount++;
        continue;
      }
      const slug = `s-${sxSlug(s.title)}`;
      outline.push({ id: slug, title: s.title, kind });
      renderedBlocks.push(`<section class="sx sx-${kind}" id="${slug}" data-outline="${esc(s.title)}">
        <header class="sx-h"><span class="sx-h-icon">${icon('bullet', 12)}</span><h2 class="sx-h-title">${esc(s.title)}</h2></header>
        <div class="sx-body">${s.hints.map(templateHintHTML).join('')}<div class="settings-muted">（暂无记录）</div></div>
      </section>`);
      continue;
    }

    const slug = `s-${sxSlug(s.title)}`;

    // Collapsible drawers for bulky bottom sections (## 证据 & ## 历史)
    if (kind === 'evidence') {
      const rowCount = visibleLines.filter((l) => /^\|\s*\*?\*?\[?E\d+/.test(l.trim())).length;
      outline.push({ id: slug, title: s.title, kind });
      renderedBlocks.push(`<details class="sx-drawer sx-evidence" id="${slug}" data-outline="${esc(s.title)}">
        <summary>${icon('book', 13)}<span>${esc(s.title)}明细表</span><span class="drawer-count">${rowCount ? `${rowCount} 条溯源记录 · 点击展开` : '点击展开'}</span></summary>
        <div class="sx-drawer-body">${sxProse(s.lines)}</div>
      </details>`);
      continue;
    }

    if (kind === 'history') {
      const count = sxBullets(visibleLines).length;
      outline.push({ id: slug, title: s.title, kind });
      renderedBlocks.push(`<details class="sx-drawer sx-history" id="${slug}" data-outline="${esc(s.title)}">
        <summary>${icon('refresh', 13)}<span>${esc(s.title)}（已归档演进记录）</span><span class="drawer-count">${count ? `${count} 条历史记录` : '展开'}</span></summary>
        <div class="sx-drawer-body">${renderSectionInner(kind, visibleLines, { sxInline, sxProse, maybeNodeLink, byId }).inner}</div>
      </details>`);
      continue;
    }

    const rendered = s.hasCodeExample
      ? { iconName: 'book', inner: sxProse(s.lines) }
      : renderSectionInner(kind, visibleLines, { sxInline, sxProse, maybeNodeLink, byId });

    outline.push({ id: slug, title: s.title, kind });
    renderedBlocks.push(`<section class="sx sx-${kind}" id="${slug}" data-outline="${esc(s.title)}">
      <header class="sx-h"><span class="sx-h-icon">${icon(rendered.iconName, 13)}</span><h2 class="sx-h-title">${esc(s.title)}</h2></header>
      <div class="sx-body">${showEmptySlots ? s.hints.map(templateHintHTML).join('') : ''}${rendered.inner}</div>
    </section>`);
  }

  return {
    html: `<div class="sx-doc">${renderedBlocks.join('')}</div>`,
    outline,
    hiddenEmptyCount,
  };
}

function renderSectionInner(kind, lines, { sxInline, sxProse, maybeNodeLink, byId }) {
  const genericList = (iconName) => {
    const bul = sxBullets(lines);
    const ord = sxOrdered(lines);
    const items = bul.length ? bul : ord;
    if (!items.length) return { iconName, inner: sxProse(lines) };
    return {
      iconName,
      inner: `<ul class="sx-bullets">${items.map((t) => `<li><span class="sx-bullet-dot"></span><span>${sxInline(t)}</span></li>`).join('')}</ul>`,
    };
  };

  switch (kind) {
    case 'info': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'info', inner: sxProse(lines) };
      const rows = items.map((raw) => {
        const ci = raw.search(/[:：]/);
        const key = ci > 0 ? raw.slice(0, ci).trim().replace(/^\*\*|\*\*$/g, '') : '';
        const isTimePrefix = /^\d{4}-\d{2}-\d{2}\s+\d{1,2}$/.test(key);
        const isUrlScheme = /^(?:https?|ftp)$/i.test(key);
        const isField = ci > 0 && ci <= 24 && !isTimePrefix && !isUrlScheme;
        return isField
          ? { k: key, v: raw.slice(ci + 1).trim(), full: false }
          : { k: '', v: raw, full: true };
      });
      return {
        iconName: 'info',
        inner: `<dl class="sx-kv">${rows.map((r) =>
          r.full
            ? `<div class="sx-kv-row"><dd class="sx-kv-full">${sxInline(r.v)}</dd></div>`
            : `<div class="sx-kv-row"><dt>${esc(r.k)}</dt><dd>${sxInline(r.v)}</dd></div>`
        ).join('')}</dl>`,
      };
    }
    case 'timeline': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'clock', inner: sxProse(lines) };
      const rows = items.map((raw) => {
        let m = raw.match(/^\*\*(\d{4}-\d{2}-\d{2})\*\*\s*([\s\S]*)$/);
        if (m) return { date: m[1], rest: m[2] };
        m = raw.match(/^(\d{4}-\d{2}-\d{2})(?:\s*[:：—]\s*|\s+)([\s\S]*)$/);
        if (m) return { date: m[1], rest: m[2] };
        return { date: '', rest: raw };
      });
      return {
        iconName: 'clock',
        inner: `<ul class="sx-tl">${rows.map((r) =>
          `<li class="sx-tl-row"><div class="sx-tl-rail"><div class="sx-tl-dot"></div></div><div class="sx-tl-content">${r.date ? `<div class="sx-tl-meta"><span class="sx-tl-d1">${esc(r.date)}</span><span class="sx-tl-d2">${esc(relTime(r.date))}</span></div>` : ''}<div class="sx-tl-text">${sxInline(r.rest)}</div></div></li>`
        ).join('')}</ul>`,
      };
    }
    case 'stance': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'eye', inner: sxProse(lines) };
      const splitStance = (text) => {
        const re = /【(观察|推断|事实|疑问)】/g;
        const segs = [];
        let last = 0;
        let m;
        let curKind = null;
        while ((m = re.exec(text)) !== null) {
          if (curKind) {
            segs.push({ kind: curKind, text: text.slice(last, m.index).trim().replace(/^[,，;；。.]+/, '').trim() });
          } else if (m.index > last) {
            const lead = text.slice(last, m.index).trim();
            if (lead) segs.push({ kind: 'lead', text: lead });
          }
          curKind = m[1];
          last = m.index + m[0].length;
        }
        if (curKind) segs.push({ kind: curKind, text: text.slice(last).trim() });
        else if (last < text.length) {
          const tail = text.slice(last).trim();
          if (tail) segs.push({ kind: 'lead', text: tail });
        }
        return segs;
      };
      const renderSegs = (segs) => {
        const cls = { '观察': 'obs', '推断': 'inf', '事实': 'fact', '疑问': 'q' };
        return segs.map((s) =>
          s.kind === 'lead'
            ? `<div class="settings-muted">${sxInline(s.text)}</div>`
            : `<div class="sx-stance-item"><span class="sx-stance-chip ${cls[s.kind] || 'obs'}">${esc(s.kind)}</span><span>${sxInline(s.text)}</span></div>`
        ).join('');
      };
      const partRe = /^\*\*([^*]+)\*\*\s*[:：]\s*([\s\S]*)$/;
      if (items.every((it) => partRe.test(it))) {
        return {
          iconName: 'people',
          inner: `<div class="sx-stance-grid">${items.map((raw) => {
            const m = raw.match(partRe);
            return `<div class="sx-stance-party"><div class="sx-stance-party-h">${maybeNodeLink(m[1])}</div><div class="sx-stance-list">${renderSegs(splitStance(m[2]))}</div></div>`;
          }).join('')}</div>`,
        };
      }
      return {
        iconName: 'eye',
        inner: `<div class="sx-stance-list">${items.map((raw) => `<div class="sx-stance-row">${renderSegs(splitStance(raw))}</div>`).join('')}</div>`,
      };
    }
    case 'perspective': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'eye', inner: sxProse(lines) };
      const tagCls = { '主张': 'claim', '意图': 'intent', '观察': 'obs', '推断': 'inf' };
      return {
        iconName: 'eye',
        inner: `<div class="sx-persps">${items.map((raw) => {
          let tag = '';
          let rest = raw;
          const tm = raw.match(/^【(主张|意图|观察|推断)】\s*([\s\S]*)$/);
          if (tm) { tag = tm[1]; rest = tm[2]; }
          let author = '';
          let date = '';
          let text = rest;
          const hm = rest.match(/^(?:(.+?)\s*·\s*)?(\d{4}-\d{2}-\d{2})\s*(?:——|—)?\s*([\s\S]*)$/);
          if (hm) { author = (hm[1] || '').trim(); date = hm[2]; text = hm[3].trim() || rest; }
          const head = [];
          if (tag) head.push(`<span class="sx-stance-chip ${tagCls[tag] || 'claim'}">${esc(tag)}</span>`);
          if (author) head.push(`<span class="sx-persp-who">${maybeNodeLink(author)}</span>`);
          if (date) head.push(`<span class="sx-persp-date">${esc(date)} · ${esc(relTime(date))}</span>`);
          return `<div class="sx-persp">${head.length ? `<div class="sx-persp-head">${head.join('')}</div>` : ''}<div>${sxInline(text)}</div></div>`;
        }).join('')}</div>`,
      };
    }
    case 'todos': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'todo', inner: sxProse(lines) };
      return {
        iconName: 'todo',
        inner: `<ul class="sx-todos">${items.map((raw) => {
          const ddl = raw.match(/ddl\s+(\d{4}-\d{2}-\d{2})/i);
          const body = raw.replace(/[,，]?\s*ddl\s+\d{4}-\d{2}-\d{2}\s*$/i, '').trim();
          const parts = body.split(/\s*[→⇒]\s*|\s*->\s*/);
          const task = parts[0].trim();
          const owner = parts.slice(1).join(' → ').trim();
          return `<li class="sx-todo"><span class="sx-todo-box"></span><span>${sxInline(task)}</span>${owner ? `<span class="sx-todo-owner">${icon('arrow', 11)} ${sxInline(owner)}</span>` : '<span></span>'}${ddl ? `<span class="sx-todo-ddl">${icon('clock', 11)} ${esc(ddl[1])}</span>` : '<span></span>'}</li>`;
        }).join('')}</ul>`,
      };
    }
    case 'noderefs': {
      const items = sxBullets(lines);
      if (!items.length) {
        const ids = sxExtractIds(lines.join('\n'));
        if (ids.length) {
          return {
            iconName: 'link',
            inner: `<div class="sx-refs"><div class="sx-refs-row sx-refs-row-full"><div class="sx-refs-chips">${ids.map((id) => nodeLinkHTML(id, byId)).join('')}</div></div></div>`,
          };
        }
        return { iconName: 'link', inner: sxProse(lines) };
      }
      return {
        iconName: 'link',
        inner: `<div class="sx-refs">${items.map((raw) => {
          const ci = raw.search(/[:：]/);
          let label = '';
          let body = raw;
          if (ci > -1) {
            label = raw.slice(0, ci).trim();
            body = raw.slice(ci + 1).trim();
          }
          const ids = sxExtractIds(body);
          return `<div class="sx-refs-row${label ? '' : ' sx-refs-row-full'}">${label ? `<div class="sx-refs-label">${esc(label)}</div>` : ''}<div class="sx-refs-chips">${ids.length ? ids.map((id) => nodeLinkHTML(id, byId)).join('') : `<span>${sxInline(body)}</span>`}</div></div>`;
        }).join('')}</div>`,
      };
    }
    case 'agenda': {
      const items = sxOrdered(lines);
      if (!items.length) return genericList('list');
      return {
        iconName: 'list',
        inner: `<ol class="sx-numbered">${items.map((t, i) => `<li><span class="sx-num">${String(i + 1).padStart(2, '0')}</span><span>${sxInline(t)}</span></li>`).join('')}</ol>`,
      };
    }
    case 'goals': {
      const ord = sxOrdered(lines);
      const items = ord.length ? ord : sxBullets(lines);
      if (!items.length) return { iconName: 'target', inner: sxProse(lines) };
      return {
        iconName: 'target',
        inner: `<ol class="sx-goals">${items.map((t, i) => `<li class="sx-goal"><span class="sx-num">${String(i + 1).padStart(2, '0')}</span><span>${sxInline(t)}</span></li>`).join('')}</ol>`,
      };
    }
    case 'keypoints': {
      const ord = sxOrdered(lines);
      const items = ord.length ? ord : sxBullets(lines);
      if (!items.length) return { iconName: 'star', inner: sxProse(lines) };
      return {
        iconName: 'star',
        inner: `<ol class="sx-keypoints">${items.map((raw, i) => {
          const m = raw.match(/^\*\*([^*]+)\*\*\s*(?:[:：]|—|-)?\s*([\s\S]*)$/);
          return `<li class="sx-keypoint"><span class="sx-num">${String(i + 1).padStart(2, '0')}</span><div>${m?.[1] ? `<div class="sx-kp-lead">${esc(m[1])}</div>` : ''}<div class="sx-kp-rest">${sxInline(m ? m[2] : raw)}</div></div></li>`;
        }).join('')}</ol>`,
      };
    }
    case 'members': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'people', inner: sxProse(lines) };
      return {
        iconName: 'people',
        inner: `<div class="sx-members">${items.map((raw) => {
          const ci = raw.search(/[:：]/);
          const role = ci > -1 ? raw.slice(0, ci).trim() : '成员';
          const rest = ci > -1 ? raw.slice(ci + 1).trim() : raw;
          const ids = sxExtractIds(rest);
          return `<div class="sx-member-row"><div class="sx-member-role">${esc(role)}</div><div class="sx-member-people">${ids.length ? ids.map((id) => nodeLinkHTML(id, byId)).join(' ') : sxInline(rest)}</div></div>`;
        }).join('')}</div>`,
      };
    }
    case 'conclusions': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'flag', inner: sxProse(lines) };
      return {
        iconName: 'flag',
        inner: `<div class="sx-conclusions">${items.map((raw) => {
          const m = raw.match(/^\*\*([^*]+)\*\*\s*[:：]\s*([\s\S]*)$/);
          return `<div class="sx-conclusion"><span class="sx-conclusion-mark">✓</span><div>${m ? `<span class="sx-conclusion-lead">${esc(m[1])}</span>` : ''}${sxInline(m ? m[2] : raw)}</div></div>`;
        }).join('')}</div>`,
      };
    }
    case 'warnings': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'warn', inner: sxProse(lines) };
      return {
        iconName: 'warn',
        inner: `<ul class="sx-warns">${items.map((t) => `<li class="sx-warn">${icon('warn', 13)}<span>${sxInline(t)}</span></li>`).join('')}</ul>`,
      };
    }
    case 'risks': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'warn', inner: sxProse(lines) };
      return {
        iconName: 'warn',
        inner: `<ul class="sx-risks">${items.map((t) => `<li class="sx-risk"><span class="sx-risk-mark">!</span><span>${sxInline(t)}</span></li>`).join('')}</ul>`,
      };
    }
    case 'takeaways': {
      const items = sxBullets(lines);
      if (!items.length) return { iconName: 'bolt', inner: sxProse(lines) };
      return {
        iconName: 'bolt',
        inner: `<ul class="sx-takeaways">${items.map((t) => `<li class="sx-takeaway"><span class="sx-take-mark">✓</span><span>${sxInline(t)}</span></li>`).join('')}</ul>`,
      };
    }
    case 'dependencies': return genericList('link');
    case 'rationale': return genericList('quote');
    case 'impact': return genericList('arrowout');
    case 'prefs': return genericList('star');
    case 'responsibilities': return genericList('check');
    case 'rules': return genericList('book');
    default: return genericList('bullet');
  }
}

// Post-render DOM enhancers: linkify node IDs, normalize /kb/ archive links, and wire [E1]/[S1] popovers!
export function enhanceProseDOM(root, { byId, evidenceMap, onNavigateNode, onShowCitation }) {
  if (!root) return;

  // 1. Linkify bare node IDs in text nodes
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  const idTextNodes = [];
  for (let n; (n = walker.nextNode());) {
    if (n.parentElement?.closest('a, code, pre, .template-hint')) continue;
    ID_RE.lastIndex = 0;
    if (ID_RE.test(n.nodeValue)) idTextNodes.push(n);
  }
  for (const textNode of idTextNodes) {
    const text = textNode.nodeValue;
    const frag = document.createDocumentFragment();
    let last = 0;
    let m;
    ID_RE.lastIndex = 0;
    while ((m = ID_RE.exec(text)) !== null) {
      if (m.index > last) frag.appendChild(document.createTextNode(text.slice(last, m.index)));
      const id = m[0];
      const target = byId[id];
      if (target) {
        const a = document.createElement('a');
        a.className = 'nodelink';
        a.href = `#node/${encodeURIComponent(id)}`;
        a.dataset.nodeId = id;
        a.innerHTML = `${typeIcon(target.type, 12)}<span>${esc(target.title)}</span>`;
        frag.appendChild(a);
      } else {
        const span = document.createElement('span');
        span.className = 'nodelink broken';
        span.textContent = id;
        frag.appendChild(span);
      }
      last = m.index + id.length;
    }
    if (last < text.length) frag.appendChild(document.createTextNode(text.slice(last)));
    textNode.parentNode.replaceChild(frag, textNode);
  }

  // 2. Normalize archive links & external target="_blank"
  const token = getApiToken();
  root.querySelectorAll('a[href]').forEach((a) => {
    if (a.dataset.nodeId) return;
    const normalized = kbArchiveHref(a.getAttribute('href'), globalThis.location?.href, token);
    if (normalized) {
      a.setAttribute('href', normalized);
      a.dataset.kbArchiveLink = 'true';
    } else if (/^https?:\/\//i.test(a.getAttribute('href') || '')) {
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
    }
  });

  // 3. Mark bottom reference target rows & turn [E1]/[S1] markers into interactive Popover triggers
  const targets = new Map();
  root.querySelectorAll('.sx-evidence tr, tr, li, p').forEach((el) => {
    const txt = (el.textContent || '').trim();
    const m = txt.match(/^\[?((?:E|S)[1-9][0-9]*)\]?(?=\s|$|[：:《|])/);
    if (m && !targets.has(m[1])) {
      el.id = `reference-${m[1].toLowerCase()}`;
      el.classList.add('reference-target');
      el.dataset.referenceTarget = m[1];
      targets.set(m[1], el);
    }
  });

  // Convert existing anchors like <a href="...">E1</a> outside target rows
  root.querySelectorAll('a').forEach((a) => {
    if (a.closest('[data-reference-target]')) return;
    const m = (a.textContent || '').trim().match(/^\[?((?:E|S)[1-9][0-9]*)\]?$/);
    if (!m) return;
    const label = m[1];
    if (!evidenceMap?.has(label) && !targets.has(label)) return;
    const origHref = a.getAttribute('href') || '';
    if (origHref && /^https?:\/\//i.test(origHref) && evidenceMap && !evidenceMap.get(label)?.url) {
      evidenceMap.set(label, { ...(evidenceMap.get(label) || { label, sourceLabel: '关联证据' }), url: origHref });
    }
    a.className = 'evidence-ref';
    a.dataset.citeLabel = label;
    a.textContent = `[${label}]`;
    a.href = `#reference-${label.toLowerCase()}`;
    a.removeAttribute('target');
  });

  // Convert plain text [E1] / [S1] markers
  const citeRe = /\[((?:E|S)[1-9][0-9]*)\]/g;
  const citeWalker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  const citeNodes = [];
  for (let n; (n = citeWalker.nextNode());) {
    if (n.parentElement?.closest('a, button, code, pre, .template-hint, [data-reference-target]')) continue;
    citeRe.lastIndex = 0;
    if (citeRe.test(n.nodeValue)) citeNodes.push(n);
  }
  for (const textNode of citeNodes) {
    const text = textNode.nodeValue;
    const frag = document.createDocumentFragment();
    let last = 0;
    let m;
    citeRe.lastIndex = 0;
    while ((m = citeRe.exec(text)) !== null) {
      const label = m[1];
      if (!evidenceMap?.has(label) && !targets.has(label)) continue;
      if (m.index > last) frag.appendChild(document.createTextNode(text.slice(last, m.index)));
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'evidence-ref';
      btn.dataset.citeLabel = label;
      btn.textContent = `[${label}]`;
      frag.appendChild(btn);
      last = m.index + m[0].length;
    }
    if (!last) continue;
    if (last < text.length) frag.appendChild(document.createTextNode(text.slice(last)));
    textNode.parentNode.replaceChild(frag, textNode);
  }

  // Wire node link clicks
  root.querySelectorAll('[data-node-id]').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.preventDefault();
      onNavigateNode?.(el.dataset.nodeId);
    });
  });

  // Wire citation popover triggers (click & hover)
  root.querySelectorAll('[data-cite-label]').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      const label = el.dataset.citeLabel;
      onShowCitation?.(el, label, evidenceMap?.get(label), targets.get(label));
    });
  });
}
