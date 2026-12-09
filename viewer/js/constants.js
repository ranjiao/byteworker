// Shared constants, semantic entity icons, date formatting, and archive link normalization.

export const DIR = {
  person: 'people',
  project: 'projects',
  area: 'areas',
  org: 'orgs',
  event: 'events',
  decision: 'decisions',
  reading: 'readings',
  thinking: 'thinkings',
};

export const KB = '../kb/';

// Priority-ordered by daily operational utility rather than alphabetical arbitrary order.
export const TYPE_ORDER = [
  'project',
  'decision',
  'event',
  'person',
  'area',
  'org',
  'reading',
  'thinking',
];

export const TYPE_LABEL = {
  person: '人员',
  project: '项目',
  area: '主题领域',
  org: '组织',
  event: '事件',
  decision: '决策',
  reading: '资料卡',
  thinking: '思考',
};

export const TYPE_HELP = {
  person: '持续更新的协作对象与通讯录档案。',
  project: '有生命周期的专项、产品或技术建设。',
  area: '常青参考知识、规范、how-to 与踩坑。',
  org: '团队、供应商或组织单元。',
  event: '会议、评审、发布或群聊窗口的定型快照。',
  decision: '已生效或可被取代的选择、原则与边界。',
  reading: '外部读物或内部路线思考、方法论、调研、白皮书的资料入口。',
  thinking: '用户持续更新的自然语言认知与推演。',
};

export const STATUS_LABEL = {
  current: '现行',
  effective: '生效中',
  active: '进行中',
  stale: '陈旧',
  superseded: '已取代',
  inactive: '已归档',
};

export const ID_RE = /\b(?:person|project|area|org|event|decision|reading|thinking)-[a-z0-9]+(?:[._-][a-z0-9]+)*\b/g;

export const THEME_OPTIONS = [
  { v: 'light', l: '纸感浅色', icon: 'sun' },
  { v: 'dark', l: '深石板色', icon: 'moon' },
  { v: 'auto', l: '跟随系统', icon: 'monitor' },
];

export const FONT_OPTIONS = [
  { v: 'system', l: '系统无衬线' },
  { v: 'pingfang', l: '苹方' },
  { v: 'noto', l: '思源黑体' },
  { v: 'yahei', l: '微软雅黑' },
  { v: 'songti', l: '人文宋体（仅正文）' },
];

export const DENSITY_OPTIONS = [
  { v: 'compact', l: '紧凑' },
  { v: 'normal', l: '标准' },
  { v: 'spacious', l: '舒展' },
];

export const WIDTH_OPTIONS = [
  { v: 'narrow', l: '窄 (620px)' },
  { v: 'normal', l: '标准 (760px)' },
  { v: 'wide', l: '宽 (960px)' },
];

export const TIMEZONE_OPTIONS = [
  'Asia/Shanghai',
  'Asia/Hong_Kong',
  'Asia/Singapore',
  'Asia/Tokyo',
  'Asia/Seoul',
  'Europe/London',
  'Europe/Berlin',
  'America/Los_Angeles',
  'America/New_York',
  'UTC',
];

export const ICONS = {
  // 8 Entity semantic icons
  type_project: '<path d="M1.8 4.2A1.4 1.4 0 0 1 3.2 2.8h2.3l1.3 1.4h4a1.4 1.4 0 0 1 1.4 1.4v4.8a1.4 1.4 0 0 1-1.4 1.4H3.2a1.4 1.4 0 0 1-1.4-1.4V4.2z"/>',
  type_decision: '<path d="M7 1.8 12.2 7 7 12.2 1.8 7 7 1.8z"/><path d="m5 7 1.4 1.4L9.2 5.6"/>',
  type_event: '<rect x="2" y="2.6" width="10" height="9.4" rx="1.4"/><path d="M4.5 1.5v2M9.5 1.5v2M2 5.4h10M7 7.4v2.2l1.6 1"/>',
  type_person: '<circle cx="7" cy="4.6" r="2.3"/><path d="M2.6 11.8c0-2.1 2-3.6 4.4-3.6s4.4 1.5 4.4 3.6"/>',
  type_area: '<circle cx="7" cy="7" r="5.2"/><path d="m9.2 4.8-1.4 3-3 1.4 1.4-3 3-1.4z"/>',
  type_org: '<rect x="5" y="1.8" width="4" height="2.8" rx="0.7"/><rect x="1.8" y="9.2" width="3.6" height="2.8" rx="0.7"/><rect x="8.6" y="9.2" width="3.6" height="2.8" rx="0.7"/><path d="M7 4.6v2.3M3.6 9.2V6.9h6.8v2.3"/>',
  type_reading: '<path d="M2.2 2.8h3.6a1.6 1.6 0 0 1 1.2.6 1.6 1.6 0 0 1 1.2-.6h3.6v8.2H8.4a1.4 1.4 0 0 0-1.4.8 1.4 1.4 0 0 0-1.4-.8H2.2V2.8z"/><path d="M7 3.5v7.8"/>',
  type_thinking: '<path d="M7 1.8a3.8 3.8 0 0 1 2.3 6.8c-.5.4-.8 1-.8 1.6H5.5c0-.6-.3-1.2-.8-1.6A3.8 3.8 0 0 1 7 1.8z"/><path d="M5.6 12h2.8"/>',

  // Workspace & UI icons
  dashboard: '<rect x="1.8" y="2" width="4.4" height="4.4" rx="1"/><rect x="7.8" y="2" width="4.4" height="2.8" rx="1"/><rect x="7.8" y="6.4" width="4.4" height="5.6" rx="1"/><rect x="1.8" y="8" width="4.4" height="4" rx="1"/>',
  catalog: '<rect x="1.8" y="2.2" width="10.4" height="9.6" rx="1.3"/><path d="M1.8 5.4h10.4M1.8 8.6h10.4M5.3 5.4v6.4"/>',
  reports: '<path d="M3 2h6l2.5 2.5V12H3V2z"/><path d="M8.8 2v2.7h2.7M5 7h4M5 9.4h4"/>',
  health: '<path d="M7 1.6 11.6 3.4v3.4c0 2.9-2 4.8-4.6 5.7-2.6-.9-4.6-2.8-4.6-5.7V3.4L7 1.6z"/><path d="m4.8 7 1.5 1.5 3-3"/>',
  dreaming: '<path d="M1.8 7h2.4l1.4-3.6 2.6 7.2 1.6-3.6h2.4"/>',
  search: '<circle cx="6.3" cy="6.3" r="4.3"/><path d="m9.6 9.6 2.8 2.8"/>',
  filter: '<path d="M2 3h10l-3.8 4.6v3.8l-2.4-1.2V7.6L2 3z"/>',
  sidebarLeft: '<rect x="1.8" y="2.2" width="10.4" height="9.6" rx="1.4"/><path d="M5.2 2.2v9.6"/>',
  sidebarRight: '<rect x="1.8" y="2.2" width="10.4" height="9.6" rx="1.4"/><path d="M8.8 2.2v9.6"/>',
  pin: '<path d="m8.8 2.2 3 3-1.4 1.4-1-.4-2.2 2.2.4 1.8-1.2 1.2-2.2-2.2-2.4 2.4m4.6-4.6-2.2-2.2 1.2-1.2 1.8.4 2.2-2.2-.4-1z"/>',
  copy: '<rect x="4.6" y="4.6" width="7.2" height="7.2" rx="1.2"/><path d="M2.4 9.4V3.2A1.2 1.2 0 0 1 3.6 2h6.2"/>',
  terminal: '<rect x="1.6" y="2.4" width="10.8" height="9.2" rx="1.4"/><path d="m4.2 5.4 2 1.6-2 1.6M7.4 8.8h2.6"/>',
  external: '<path d="M8.2 2.4h3.4v3.4M11.4 2.6 6.4 7.6M10.4 8v3.2a1 1 0 0 1-1 1H2.8a1 1 0 0 1-1-1V4.6a1 1 0 0 1 1-1H6"/>',
  chevronLeft: '<path d="M8.8 3.2 5 7l3.8 3.8"/>',
  chevronRight: '<path d="M5.2 3.2 9 7l-3.8 3.8"/>',
  chevronDown: '<path d="M3.4 5.2 7 8.8l3.6-3.6"/>',
  gear: '<path d="M2 3.5h3M8 3.5h4M2 7h6M11 7h1M2 10.5h1M6 10.5h6"/><circle cx="6.5" cy="3.5" r="1.5"/><circle cx="9.5" cy="7" r="1.5"/><circle cx="4.5" cy="10.5" r="1.5"/>',
  x: '<path d="M3.2 3.2l7.6 7.6M10.8 3.2l-7.6 7.6"/>',
  sun: '<circle cx="7" cy="7" r="2.5"/><path d="M7 1.2v1.4M7 11.4v1.4M1.2 7h1.4M11.4 7h1.4M2.8 2.8l1 1M10.2 10.2l1 1M2.8 11.2l1-1M10.2 3.8l1-1"/>',
  moon: '<path d="M11.2 7.4a4.2 4.2 0 1 1-4.6-4.6 3.2 3.2 0 0 0 4.6 4.6z"/>',
  monitor: '<rect x="1.6" y="2.4" width="10.8" height="7.4" rx="1.3"/><path d="M7 9.8v2.2m-2.2 0h4.4"/>',
  info: '<circle cx="7" cy="7" r="5.3"/><path d="M7 4.4h.01M7 6.5V10"/>',
  clock: '<circle cx="7" cy="7" r="5.1"/><path d="M7 4v3.2l2.1 1.2"/>',
  people: '<circle cx="5.2" cy="4.8" r="2"/><circle cx="9.8" cy="5.4" r="1.5"/><path d="M1.8 11.4c0-1.7 1.5-3 3.4-3s3.4 1.3 3.4 3M8.8 11.4c0-1.4 1.1-2.4 2.4-2.4"/>',
  eye: '<path d="M1.6 7s2-3.8 5.4-3.8S12.4 7 12.4 7s-2 3.8-5.4 3.8S1.6 7 1.6 7z"/><circle cx="7" cy="7" r="1.6"/>',
  todo: '<rect x="2.2" y="2.4" width="9.4" height="9.4" rx="1.5"/><path d="m4.6 7.1 1.6 1.6 3.2-3.2"/>',
  link: '<path d="M5.2 8.8a2.2 2.2 0 0 1 0-3.1l1.9-1.9a2.2 2.2 0 0 1 3.1 3.1L8.8 8.2"/><path d="M8.8 5.2a2.2 2.2 0 0 1 0 3.1l-1.9 1.9a2.2 2.2 0 0 1-3.1-3.1L5.2 5.8"/>',
  list: '<path d="M2.4 4h9.2M2.4 7h9.2M2.4 10h6.2"/>',
  target: '<circle cx="7" cy="7" r="5.1"/><circle cx="7" cy="7" r="2.5"/><circle cx="7" cy="7" r="0.7"/>',
  bolt: '<path d="M7.8 1.4 3.2 7.8h3.1l-.9 4.8 5.4-6.4H7.6l.2-4.8z"/>',
  flag: '<path d="M3.2 12.6V2.2h6.2l-1 2.1 1 2.1H3.2"/>',
  warn: '<path d="M7 1.8 12.6 11.8H1.4L7 1.8z"/><path d="M7 5.8v2.6M7 10.2h.01"/>',
  quote: '<path d="M3.2 5h2v2.8a2.8 2.8 0 0 1-2.8 2.8M8.4 5h2v2.8a2.8 2.8 0 0 1-2.8 2.8"/>',
  arrowout: '<path d="M5 10v1.2H3.6V4.8H5M10.4 4.2H9.2L7 2 4.8 4.2M7 2v6.2"/>',
  star: '<path d="m7 1.7 1.6 3.3 3.7.5-2.7 2.6.6 3.7L7 10.1l-3.2 1.7.6-3.7-2.7-2.6 3.7-.5L7 1.7z"/>',
  refresh: '<path d="M11.2 7a4.2 4.2 0 1 1-1.1-2.8M11.2 2v2.8H8.4"/>',
  check: '<path d="m3 7.2 2.7 2.7 5.3-5.6"/>',
  book: '<path d="M2.2 2.8h3.6a1.6 1.6 0 0 1 1.2.6 1.6 1.6 0 0 1 1.2-.6h3.6v8.2H8.4a1.4 1.4 0 0 0-1.4.8 1.4 1.4 0 0 0-1.4-.8H2.2V2.8z"/>',
  bullet: '<circle cx="7" cy="7" r="2"/>',
  arrow: '<path d="M2.8 7h8.2M8 4l3 3-3 3"/>',
  plus: '<path d="M7 2.6v8.8M2.6 7h8.8"/>',
  trash: '<path d="M2.8 4h8.4M5.2 4V2.6h3.6V4M4 4l.6 7.6h4.8L10 4"/>',
  keyboard: '<rect x="1.4" y="3.2" width="11.2" height="7.6" rx="1.3"/><path d="M3.6 5.6h.8M6 5.6h.8M8.4 5.6h.8M10.2 5.6h.4M4.2 8.4h5.6"/>',
  outline: '<path d="M4.6 3.8h7M4.6 7h7M4.6 10.2h4.6M2.3 3.8h.01M2.3 7h.01M2.3 10.2h.01"/>',
};

export function icon(name, size = 14) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;
}

export function typeIcon(type, size = 13) {
  return icon(`type_${type}`, size);
}

export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));
}

export function nodeDir(id) {
  const pfx = String(id || '').split('-')[0];
  return DIR[pfx] || null;
}

export function kbArchiveHref(href, originHref = window.location.href, apiToken = '') {
  const value = String(href || '').trim();
  if (!value || value.startsWith('#')) return '';
  let path = value;
  if (/^kb\//i.test(value)) path = '../' + value;
  else if (!value.startsWith('//')) {
    path = value.replace(
      /^(?:\.\.\/|\.\/|\/)*(?=(?:raw_data|knowledge|provenance|journal|reports)(?:\/|[?#]|$))/i,
      KB
    );
  }
  let base;
  let url;
  try {
    base = new URL(originHref);
    url = new URL(path, base);
  } catch {
    return '';
  }
  if (url.origin !== base.origin || !url.pathname.startsWith('/kb/')) return '';
  if (apiToken) url.searchParams.set('api_token', apiToken);
  else url.searchParams.delete('api_token');
  return url.href;
}

// ---- Date & Freshness Utilities ---------------------------------
export function parseDateValue(value) {
  if (!value) return NaN;
  const s = String(value).trim().replace(/^["']|["']$/g, '');
  let m = s.match(/^(\d{4})(\d{2})(\d{2})$/);
  if (m) return new Date(+m[1], +m[2] - 1, +m[3]).getTime();
  m = s.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
  if (m) return new Date(+m[1], +m[2] - 1, +m[3]).getTime();
  const parsed = Date.parse(s.replace(/^(\d{4}-\d{2}-\d{2})\s+/, '$1T'));
  return Number.isNaN(parsed) ? NaN : parsed;
}

export function isDateOnlyValue(value) {
  if (!value) return false;
  const s = String(value).trim().replace(/^["']|["']$/g, '');
  return /^\d{8}$/.test(s) || /^\d{4}[-/]\d{1,2}[-/]\d{1,2}$/.test(s);
}

export function calendarDayAge(timestamp) {
  const now = new Date(Date.now());
  const then = new Date(timestamp);
  const nowDay = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const thenDay = Date.UTC(then.getFullYear(), then.getMonth(), then.getDate());
  return Math.max(0, Math.floor((nowDay - thenDay) / 86400000));
}

export function updatedValue(n) {
  return n?.updated || n?.last_verified || n?.created || '';
}

export function updatedSortKey(n) {
  const t = parseDateValue(updatedValue(n));
  return Number.isNaN(t) ? -Infinity : t;
}

export function updatedLabel(n) {
  const t = updatedSortKey(n);
  if (!Number.isFinite(t)) return '—';
  if (isDateOnlyValue(updatedValue(n))) {
    const days = calendarDayAge(t);
    if (days === 0) return '今天';
    if (days === 1) return '昨天';
    return `${days}天`;
  }
  const minutes = Math.floor(Math.max(0, Date.now() - t) / 60000);
  if (minutes < 1) return '刚刚';
  if (minutes < 60) return `${minutes}分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}小时前`;
  return `${Math.floor(hours / 24)}天`;
}

export function updatedChip(n) {
  const value = updatedValue(n);
  const field = n?.updated ? '最近更新' : n?.last_verified ? '上次核实' : '创建日期';
  const title = Number.isFinite(updatedSortKey(n)) ? `${field}：${value}` : '日期未知';
  return `<span class="updated" title="${esc(title)}">${esc(updatedLabel(n))}</span>`;
}

export function relTime(date) {
  if (!date) return '—';
  const ts = parseDateValue(date);
  if (!Number.isFinite(ts)) return '—';
  const d = calendarDayAge(ts);
  if (d <= 0) return '今天';
  if (d === 1) return '昨天';
  if (d < 7) return `${d} 天前`;
  if (d < 30) return `${Math.floor(d / 7)} 周前`;
  if (d < 365) return `${Math.floor(d / 30)} 个月前`;
  return `${Math.floor(d / 365)} 年前`;
}
