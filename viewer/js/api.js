// API client, session token scrubbing, and Markdown frontmatter parser.

import { KB } from './constants.js';

let sessionToken = '';

export function initSessionToken() {
  const loc = globalThis.location;
  if (!loc) return '';
  const storageKey = `bw.viewer.token.${loc.host || 'local'}`;
  const rawSearch = String(loc.search || '');
  const params = new URLSearchParams(rawSearch);
  const fromQuery = params.get('api_token') || '';
  if (fromQuery) {
    sessionToken = fromQuery;
    try {
      globalThis.sessionStorage?.setItem(storageKey, fromQuery);
    } catch { /* ignore private mode errors */ }
    // Scrub api_token from visible address bar to prevent shoulder-surfing / screenshot leaks.
    params.delete('api_token');
    const cleanQuery = params.toString();
    const cleanUrl = `${loc.pathname || '/app/index.html'}${cleanQuery ? '?' + cleanQuery : ''}${loc.hash || ''}`;
    try {
      globalThis.history?.replaceState?.(null, '', cleanUrl);
    } catch { /* ignore test mock environments */ }
    return sessionToken;
  }
  try {
    sessionToken = globalThis.sessionStorage?.getItem(storageKey) || '';
  } catch {
    sessionToken = '';
  }
  return sessionToken;
}

export function getApiToken() {
  return sessionToken;
}

export function withTokenHref(path) {
  if (!sessionToken) return path;
  const sep = path.includes('?') ? '&' : '?';
  return `${path}${sep}api_token=${encodeURIComponent(sessionToken)}`;
}

function authHeaders(extra = {}) {
  const headers = { ...extra };
  if (sessionToken) headers['X-Byteworker-Token'] = sessionToken;
  return headers;
}

export async function apiJson(path, { method = 'GET', body } = {}) {
  const headers = authHeaders({ Accept: 'application/json' });
  const options = { method, headers, cache: 'no-store' };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || payload?.error) {
    const err = payload?.error || {};
    const msg = (err.message || err.code || `HTTP ${response.status}`) +
      (err.trace_id ? ` (诊断编号 ${err.trace_id})` : '');
    const error = new Error(msg);
    error.status = response.status;
    error.code = err.code || '';
    throw error;
  }
  return payload;
}

export async function fetchIndex() {
  return apiJson('/api/index');
}

export async function searchKb(query, limit = 30) {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  return apiJson(`/api/search?${params.toString()}`);
}

export async function fetchDashboard() {
  return apiJson('/api/dashboard');
}

export async function patchDashboard(payload) {
  return apiJson('/api/dashboard', { method: 'PATCH', body: payload });
}

export async function fetchHealth() {
  return apiJson('/api/health');
}

export async function fetchSettings() {
  return apiJson('/api/settings');
}

export async function patchSettings(patch) {
  return apiJson('/api/settings', { method: 'PATCH', body: patch });
}

export async function fetchDreamingRuns({ limit = 200, since = '' } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (since) params.set('since', since);
  return apiJson(`/api/dreaming/runs?${params.toString()}`);
}

export async function fetchDreamingRunDetail(runId) {
  return apiJson(`/api/dreaming/runs/${encodeURIComponent(runId)}`);
}

export async function fetchDreamingDiagnosis({ tickId = '', runId = '' } = {}) {
  const params = new URLSearchParams();
  if (tickId) params.set('tick_id', tickId);
  if (runId) params.set('run_id', runId);
  const qs = params.toString();
  return apiJson(`/api/dreaming/diagnose${qs ? '?' + qs : ''}`);
}

export async function requestDreamingFeedback(runId, action) {
  const response = await fetch('/api/dreaming/feedback', {
    method: 'POST',
    cache: 'no-store',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ run_id: runId, action }),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload?.error?.message || `反馈生成失败 (HTTP ${response.status})`);
  }
  if (action === 'bundle') {
    return response.blob();
  }
  return response.json();
}

export async function fetchKbText(relPath, reloadToken = '') {
  const clean = String(relPath || '').replace(/^(?:\.\.\/kb\/|\/kb\/|kb\/)/, '');
  let url = KB + clean;
  if (reloadToken) {
    url += (url.includes('?') ? '&' : '?') + 'v=' + encodeURIComponent(reloadToken);
  }
  const response = await fetch(url, {
    cache: 'no-store',
    headers: authHeaders(),
  });
  if (!response.ok) {
    const error = new Error(`找不到文件: ${clean} (HTTP ${response.status})`);
    error.status = response.status;
    throw error;
  }
  return response.text();
}

export function parseFM(text) {
  const m = String(text || '').match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/);
  if (!m) return { fm: {}, body: String(text || '') };
  const fm = {};
  const lines = m[1].split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const km = lines[i].match(/^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$/);
    if (!km) continue;
    const k = km[1];
    const v = km[2].trim();
    if (v === '') {
      const arr = [];
      while (i + 1 < lines.length && /^\s*-\s+/.test(lines[i + 1])) {
        arr.push(lines[++i].replace(/^\s*-\s+/, '').trim().replace(/^["']|["']$/g, ''));
      }
      fm[k] = arr.length ? arr : '';
    } else if (v.startsWith('[') && v.endsWith(']')) {
      fm[k] = v
        .slice(1, -1)
        .split(',')
        .map((s) => s.trim().replace(/^["']|["']$/g, ''))
        .filter(Boolean);
    } else {
      fm[k] = v.replace(/^["']|["']$/g, '');
    }
  }
  return { fm, body: m[2] };
}
