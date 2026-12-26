'use strict';
// Server data is rendered only via textContent / createElement, never innerHTML.

const $ = (id) => document.getElementById(id);
const TOKEN = document.querySelector('meta[name="dcc-token"]').content;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}

function button(label, onClick, disabled) {
  const b = el('button', null, label);
  b.type = 'button';
  b.disabled = !!disabled;
  b.addEventListener('click', onClick);
  return b;
}

// ---------- API ----------
async function api(method, url, body) {
  const opts = { method, cache: 'no-store', headers: { 'X-DCC-Token': TOKEN } };
  if (method !== 'GET') {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body === undefined ? {} : body);
  }
  let res;
  try {
    res = await fetch(url, opts);
  } catch (e) {
    throw Object.assign(new Error('network error'), { status: 0 });
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* non-JSON body */ }
  if (!res.ok) {
    let detail = data && data.detail;
    if (Array.isArray(detail)) { // FastAPI 422: [{loc, msg}, ...]
      detail = detail.map((d) => ((d.loc || []).slice(1).join('.') + ': ' + d.msg)).join('; ');
    }
    if (typeof detail !== 'string') detail = detail ? JSON.stringify(detail) : (res.statusText || 'error');
    if (res.status === 403 && detail === 'invalid token') $('banner').hidden = false;
    throw Object.assign(new Error(detail), { status: res.status });
  }
  return data;
}

function errText(e) {
  if (e.status === undefined) return e.message; // client-side validation
  if (e.status === 504) return 'timeout: ' + e.message;
  if (e.status === 503 || e.status === 0) return 'unavailable: ' + e.message;
  return 'error ' + e.status + ': ' + e.message;
}

function setStatus(name, err) {
  const s = $(name + '-status');
  s.textContent = err ? (s.dataset.label ? s.dataset.label + ' ' : '') + errText(err) : '';
  s.classList.toggle('err', !!err);
  const panel = $('panel-' + name);
  if (panel) panel.classList.toggle('stale', !!err);
}

// ---------- Polling: one in-flight request per panel, paused while hidden ----------
const pollers = [];
function poll(name, fn, ms) {
  let busy = false, pending = false;
  const run = async () => {
    if (busy) { pending = true; return; } // re-run once after the in-flight request
    busy = true;
    try { await fn(); setStatus(name, null); }
    catch (e) { setStatus(name, e); }
    finally {
      busy = false;
      if (pending) { pending = false; run(); }
    }
  };
  pollers.push(run);
  setInterval(() => { if (!document.hidden) run(); }, ms);
  run();
  return run;
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) pollers.forEach((run) => run());
});

// ---------- Formatting ----------
function fmtBytes(n) {
  if (typeof n !== 'number' || !isFinite(n)) return '-';
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  let i = 0;
  while (Math.abs(n) >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return (i === 0 ? n : n.toFixed(1)) + ' ' + units[i];
}

function fmtUptime(s) {
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return (d ? d + 'd ' : '') + h + 'h ' + m + 'm';
}

function fmtRelative(iso) {
  const t = Date.parse(iso);
  if (isNaN(t)) return '';
  const s = Math.max(0, (Date.now() - t) / 1000);
  const steps = [[60, 's'], [60, 'm'], [24, 'h'], [30, 'd'], [12, 'mo']];
  let v = s;
  for (const [div, unit] of steps) {
    if (v < div) return unit === 's' ? 'just now' : Math.floor(v) + unit + ' ago';
    v /= div;
  }
  return Math.floor(v) + 'y ago';
}

function pct(v) {
  const n = Number(v);
  return isFinite(n) ? Math.min(100, Math.max(0, n)) : 0;
}

function bar(percent, cls) {
  const p = pct(percent);
  const b = el('div', 'bar ' + (cls || ''));
  const f = el('div', 'fill' + (p >= 90 ? ' hot' : p >= 70 ? ' warm' : ''));
  f.style.width = p + '%';
  b.append(f);
  return b;
}

function meter(label, percent, detail) {
  const row = el('div', 'meter');
  const head = el('div', 'meter-head');
  head.append(el('span', null, label), el('span', 'muted', detail));
  row.append(head, bar(percent));
  return row;
}

function badge(text, cls) { return el('span', 'badge ' + (cls || ''), text); }

// ---------- System ----------
async function loadSystem() {
  const d = await api('GET', '/api/system');
  const body = $('system-body');
  const cores = el('div', 'cores');
  (d.per_core || []).forEach((c, i) => {
    const core = el('div', 'core');
    core.title = 'Core ' + i + ': ' + pct(c).toFixed(0) + '%';
    const f = el('div', 'core-fill' + (c >= 90 ? ' hot' : c >= 70 ? ' warm' : ''));
    f.style.height = pct(c) + '%';
    core.append(f);
    cores.append(core);
  });
  const ram = d.ram || {};
  const disks = el('div', 'disks');
  (d.disks || []).forEach((k) => {
    disks.append(meter(k.mountpoint, k.percent, fmtBytes(k.used) + ' / ' + fmtBytes(k.total) + ' (' + fmtBytes(k.free) + ' free)'));
  });
  body.replaceChildren(
    meter('CPU', d.cpu_percent, pct(d.cpu_percent).toFixed(1) + '%'),
    cores,
    meter('RAM', ram.percent, fmtBytes(ram.used) + ' / ' + fmtBytes(ram.total) + ' (' + pct(ram.percent).toFixed(1) + '%)'),
    el('h3', null, 'Disks'),
    disks,
    el('div', 'uptime muted', 'Uptime: ' + fmtUptime(d.uptime_seconds || 0)),
  );
}

// ---------- Repos ----------
let repos = [];
let fetching = false;
let reposVersion = 0;

// Owner-edited meta (pinned/tags/links/note/todos) and external info keyed by repo `key`.
let meta = {};
let metaLoaded = false; // edits are disabled until stored meta is known, so a save cannot wipe it
let activeTag = null;
const ext = { github: { data: {}, tried: false, force: false }, vercel: { data: {}, tried: false, force: false } };

function metaOf(key) {
  return Object.assign({ pinned: false, tags: [], links: [], note: '', todos: [] }, meta[key]);
}

function safeUrl(u) {
  try { const p = new URL(u).protocol; return p === 'http:' || p === 'https:'; }
  catch (e) { return false; }
}

// Anchor only for http(s) URLs; anything else renders as plain text.
function link(text, url, cls) {
  if (!safeUrl(url)) return el('span', cls, text);
  const a = el('a', cls, text);
  a.href = url;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}

function commitTime(r) {
  const t = r.last_commit ? Date.parse(r.last_commit.date) : NaN;
  return isNaN(t) ? 0 : t;
}

// Re-rendering replaces the buttons; keep keyboard focus on the equivalent one (data-focus = key|role).
function focusById(id) {
  const t = id && [...document.querySelectorAll('[data-focus]')].find((e) => e.dataset.focus === id);
  if (t) t.focus({ preventScroll: true });
}

function renderProjects() {
  const a = document.activeElement;
  const focusId = a && a.dataset && a.dataset.focus;
  renderProjectsNow();
  if (focusId && document.activeElement !== a) focusById(focusId);
}

function renderProjectsNow() {
  const q = $('repos-filter').value.trim().toLowerCase();
  const onlyDirty = $('repos-dirty').checked;
  renderChips();
  const cards = repos
    .filter((r) => !onlyDirty || r.dirty)
    .filter((r) => !activeTag || metaOf(r.key).tags.includes(activeTag))
    .filter((r) => !q || [r.name, r.path, r.branch, r.project_type, r.github, ...metaOf(r.key).tags]
      .some((v) => v && String(v).toLowerCase().includes(q)))
    .sort((a, b) => (metaOf(b.key).pinned - metaOf(a.key).pinned) || (commitTime(b) - commitTime(a)))
    .map(card);
  if (!cards.length) cards.push(el('div', 'muted empty', repos.length ? 'No matching projects' : 'No projects'));
  $('cards').replaceChildren(...cards);
}

function renderChips() {
  const tags = new Set();
  repos.forEach((r) => metaOf(r.key).tags.forEach((t) => tags.add(t)));
  if (activeTag && !tags.has(activeTag)) activeTag = null;
  const chips = tags.size ? [chip('All', null), ...[...tags].sort().map((t) => chip(t, t))] : [];
  $('tag-chips').replaceChildren(...chips);
}

function chip(label, tag) {
  const b = button(label, () => { activeTag = tag; renderProjects(); });
  b.className = 'chip';
  b.dataset.focus = 'chip|' + (tag === null ? '' : tag);
  b.setAttribute('aria-pressed', String(activeTag === tag));
  return b;
}

function ciBadge(ci) {
  if (!ci) return el('span', 'muted small', 'no CI');
  const state = ci.status === 'completed' ? (ci.conclusion || 'completed') : ci.status;
  const cls = state === 'success' ? 'ok'
    : ['failure', 'timed_out', 'startup_failure'].includes(state) ? 'bad'
    : ['in_progress', 'queued', 'waiting', 'pending', 'requested'].includes(state) ? 'info' : 'warn';
  const b = link('CI ' + state, ci.url, 'badge ' + cls);
  b.title = ci.workflow + ' on ' + ci.branch + ' - ' + fmtRelative(ci.created_at);
  return b;
}

function deployBadge(d) {
  const state = String(d.state || 'unknown').toLowerCase();
  const cls = state === 'ready' ? 'ok' : state === 'error' ? 'bad'
    : ['building', 'queued', 'initializing'].includes(state) ? 'info' : 'warn';
  const b = link(state, d.url, 'badge ' + cls);
  b.title = d.url + ' - ' + fmtRelative(d.created_at);
  return b;
}

// Summary line for one external source; `fill` adds the source-specific badges.
// With `error` set the data may be partial: show what is present plus the error as a note.
function extSummary(name, label, key, fill) {
  const box = el('div', 'svc');
  box.append(el('span', 'svc-label', label));
  const s = ext[name], info = s.data[key];
  if (!info) { box.append(el('span', 'muted small', s.tried ? 'n/a' : '...')); return box; }
  fill(box, info);
  if (info.error) {
    const e = el('span', 'err small ellipsis', info.error);
    e.title = info.error;
    box.append(e);
  }
  return box;
}

// Partial GitHub data: a part that failed is empty, so with an error only non-empty parts are shown.
function ghParts(info) {
  const prs = info.prs || [], issues = info.issues || [], all = !info.error;
  return { prs: (all || prs.length) ? prs : null, issues: (all || issues.length) ? issues : null, ci: (all || info.ci) ? info.ci : undefined };
}

function card(r) {
  const m = metaOf(r.key);
  const c = el('article', 'card' + (m.pinned ? ' pinned' : ''));

  const head = el('div', 'card-head');
  const title = el('div', 'card-title', r.name);
  title.title = r.path;
  const pin = button(m.pinned ? '★' : '☆', () => togglePin(r), !metaLoaded);
  pin.className = 'icon pin' + (m.pinned ? ' on' : '');
  pin.dataset.focus = r.key + '|pin';
  pin.setAttribute('aria-pressed', String(m.pinned));
  pin.setAttribute('aria-label', (m.pinned ? 'Unpin ' : 'Pin ') + r.name);
  pin.title = m.pinned ? 'Unpin' : 'Pin';
  head.append(title, badge(r.project_type, 'type'), pin);
  c.append(head);
  if (r.error) c.append(el('div', 'err small', r.error));

  const git = el('div', 'card-row');
  const unknown = r.error && r.branch === null; // status failed: state is unknown
  git.append(el('span', 'branch', r.branch || '-'));
  if (!unknown) {
    git.append(r.dirty ? badge(r.changed + ' changed', 'warn') : badge('clean', 'ok'));
    if (r.ahead === null || r.ahead === undefined) git.append(el('span', 'muted small', 'no upstream'));
    else git.append(el('span', 'small nowrap', '↑' + r.ahead + ' ↓' + r.behind));
  }
  c.append(git);

  if (r.last_commit) {
    const commit = el('div', 'card-commit');
    const subj = el('span', 'ellipsis', r.last_commit.subject);
    subj.title = r.last_commit.hash + ' ' + r.last_commit.subject;
    const date = el('span', 'muted small nowrap', fmtRelative(r.last_commit.date));
    date.title = r.last_commit.date;
    commit.append(subj, date);
    c.append(commit);
  }

  const svc = el('div', 'services');
  if (r.github) {
    svc.append(extSummary('github', 'GitHub', r.key, (box, info) => {
      const g = ghParts(info);
      if (g.prs) box.append(badge(g.prs.length + (info.prs_more ? '+' : '') + ' PR', g.prs.length ? 'info' : ''));
      if (g.issues) box.append(badge(g.issues.length + (info.issues_more ? '+' : '') + ' issues', g.issues.length ? 'warn' : ''));
      if (g.ci !== undefined) box.append(ciBadge(g.ci));
    }));
  }
  if (r.vercel_linked) {
    svc.append(extSummary('vercel', 'Vercel', r.key, (box, info) => {
      const d = (info.deployments || [])[0];
      if (!d) { if (!info.error) box.append(el('span', 'muted small', 'no deployments')); return; }
      box.append(deployBadge(d), el('span', 'muted small', (d.target || 'preview') + ' - ' + fmtRelative(d.created_at)));
    }));
  }
  if (svc.children.length) c.append(svc);

  const notes = el('div', 'card-notes');
  if (m.todos.length) {
    const done = m.todos.filter((t) => t.done).length;
    notes.append(badge('TODO ' + done + '/' + m.todos.length, done === m.todos.length ? 'ok' : ''));
  }
  const firstLine = m.note.split('\n').find((l) => l.trim());
  if (firstLine) {
    const n = el('span', 'note-line ellipsis', firstLine);
    n.title = m.note;
    notes.append(n);
  }
  if (notes.children.length) c.append(notes);

  if (m.tags.length) {
    const tags = el('div', 'card-tags');
    m.tags.forEach((t) => tags.append(badge(t, 'tag')));
    c.append(tags);
  }

  const acts = el('div', 'card-actions');
  acts.append(
    button('Edit', () => openEdit(r), !metaLoaded),
    button('Details', () => openDetail(r)),
    button('VS Code', () => openPath(r.path, 'vscode')),
    button('Explorer', () => openPath(r.path, 'explorer')),
  );
  ['edit', 'details', 'vscode', 'explorer'].forEach((role, i) => { acts.children[i].dataset.focus = r.key + '|' + role; });
  c.append(acts);
  return c;
}

// Meta writes run one at a time; each re-reads stored meta (another tab may have changed it),
// applies `change` to the fresh copy and PUTs it, so a pin and an Edit save never overwrite each other.
let metaChain = Promise.resolve();
function updateMeta(key, change) {
  const run = metaChain.then(async () => {
    meta = (await api('GET', '/api/meta')) || {};
    const m = metaOf(key);
    change(m);
    meta[key] = await api('PUT', '/api/meta/' + encodeURIComponent(key), m);
  });
  metaChain = run.catch(() => {});
  return run.finally(renderProjects);
}

async function togglePin(r) {
  try { await updateMeta(r.key, (m) => { m.pinned = !m.pinned; }); setStatus('meta', null); }
  catch (e) { setStatus('meta', e); }
}

async function loadMeta() {
  if (metaLoaded) return;
  meta = (await api('GET', '/api/meta')) || {};
  metaLoaded = true;
  renderProjects();
}

function loadExt(name) {
  return async () => {
    const s = ext[name];
    const refresh = s.force ? 1 : 0;
    s.force = false;
    try { s.data = (await api('GET', '/api/' + name + '?refresh=' + refresh)) || {}; }
    finally { s.tried = true; renderProjects(); }
  };
}

// ---------- Project detail ----------
function section(title, items, empty) {
  const out = [el('h3', null, title)];
  if (!items.length) out.push(el('div', 'muted small', empty));
  else { const ul = el('ul', 'detail-list'); ul.append(...items); out.push(ul); }
  return out;
}

function itemLi(text, url, sub) {
  const li = el('li');
  li.append(link(text, url), el('div', 'muted small', sub));
  return li;
}

function openDetail(r) {
  const m = metaOf(r.key);
  $('detail-title').textContent = r.name;
  const parts = [el('div', 'muted small', r.path)];
  if (r.github) parts.push(link(r.github, 'https://github.com/' + r.github, 'small'));

  if (m.links.length) parts.push(...section('Links', m.links.map((l) => itemLi(l.title || l.url, l.url, l.url)), ''));
  if (m.note) parts.push(el('h3', null, 'Note'), el('pre', 'note', m.note));
  if (m.todos.length) {
    parts.push(...section('TODO', m.todos.map((t) => el('li', t.done ? 'done' : null, (t.done ? '☑ ' : '☐ ') + t.text)), ''));
  }

  if (r.github) {
    const info = ext.github.data[r.key];
    if (!info) parts.push(el('h3', null, 'GitHub'), el('div', 'muted small', 'Not loaded'));
    else {
      const g = ghParts(info);
      if (info.error) parts.push(el('h3', null, 'GitHub'), el('div', 'err small', info.error));
      if (g.prs) parts.push(...section('Pull requests', g.prs.map((p) => itemLi('#' + p.number + ' ' + p.title, p.url,
        (p.is_draft ? 'draft - ' : '') + p.author + ' - updated ' + fmtRelative(p.updated_at))), 'No open PRs'));
      if (g.issues) parts.push(...section('Issues', g.issues.map((i) => itemLi('#' + i.number + ' ' + i.title, i.url,
        'updated ' + fmtRelative(i.updated_at))), 'No open issues'));
      if (g.ci) parts.push(el('h3', null, 'Latest CI'), ciBadge(g.ci));
    }
  }

  if (r.vercel_linked) {
    const info = ext.vercel.data[r.key];
    if (!info) parts.push(el('h3', null, 'Vercel'), el('div', 'muted small', 'Not loaded'));
    else if (info.error) parts.push(el('h3', null, 'Vercel'), el('div', 'err small', info.error));
    else {
      parts.push(...section('Vercel' + (info.project ? ': ' + info.project : ''), (info.deployments || []).map((d) => {
        const li = el('li');
        li.append(deployBadge(d), link(d.url, d.url), el('span', 'muted small', ' ' + (d.target || 'preview') + ' - ' + fmtRelative(d.created_at)));
        return li;
      }), 'No deployments'));
    }
  }
  $('detail-body').replaceChildren(...parts);
  returnFocus = r.key + '|details';
  $('detail-dialog').showModal();
}

// ---------- Edit dialog ----------
let editKey = null;
let returnFocus = null; // opener of the open dialog; it may have been re-rendered while the dialog was open
function restoreFocus() {
  if (document.activeElement === document.body || !document.activeElement) focusById(returnFocus);
}

function textInput(value, placeholder, max, cls, label) {
  const i = el('input', cls);
  i.type = 'text';
  i.value = value || '';
  i.placeholder = placeholder;
  i.setAttribute('aria-label', label);
  i.maxLength = max;
  return i;
}

function removeButton(row, label) {
  const b = button('✕', () => row.remove());
  b.className = 'icon';
  b.setAttribute('aria-label', label);
  return b;
}

function linkRow(l) {
  const row = el('div', 'row link-row');
  row.append(textInput(l.title, 'Title', 100, 'link-title', 'Link title'),
    textInput(l.url, 'https://...', 2000, 'link-url', 'Link URL'), removeButton(row, 'Remove link'));
  return row;
}

function todoRow(t) {
  const li = el('li', 'row');
  li.dataset.id = t.id;
  const cb = el('input');
  cb.type = 'checkbox';
  cb.checked = !!t.done;
  const text = textInput(t.text, 'Task', 500, 'todo-text');
  const rm = removeButton(li, '');
  const label = () => {
    cb.setAttribute('aria-label', 'Done: ' + text.value);
    text.setAttribute('aria-label', 'Task: ' + text.value);
    rm.setAttribute('aria-label', 'Remove task: ' + text.value);
  };
  label();
  text.addEventListener('input', label);
  li.append(cb, text, rm);
  return li;
}

function newTodoId() { return 't' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

function addTodo() {
  const input = $('edit-todo-new');
  const text = input.value.trim();
  if (!text) return;
  $('edit-todos').append(todoRow({ id: newTodoId(), text, done: false }));
  input.value = '';
}

async function openEdit(r) {
  // Wait for queued writes, then re-read so notes/todos saved from another tab are not overwritten.
  try {
    await metaChain;
    meta = (await api('GET', '/api/meta')) || {};
    setStatus('meta', null);
  } catch (e) { setStatus('meta', e); return; }
  if ($('edit-dialog').open) return;
  renderProjects();
  editKey = r.key;
  const m = metaOf(r.key);
  $('edit-title').textContent = 'Edit: ' + r.name;
  $('edit-tags').value = m.tags.join(', ');
  $('edit-links').replaceChildren(...m.links.map(linkRow));
  $('edit-note').value = m.note;
  $('edit-todos').replaceChildren(...m.todos.map(todoRow));
  $('edit-todo-new').value = '';
  setStatus('edit', null);
  returnFocus = r.key + '|edit';
  $('edit-dialog').showModal();
}

function collectMeta() {
  const tags = [...new Set($('edit-tags').value.split(',').map((s) => s.trim()).filter(Boolean))];
  const links = [...$('edit-links').children]
    .map((row) => ({ title: row.querySelector('.link-title').value.trim(), url: row.querySelector('.link-url').value.trim() }))
    .filter((l) => l.title || l.url);
  const bad = links.find((l) => !safeUrl(l.url));
  if (bad) throw new Error('Link URL must start with http:// or https:// (' + (bad.url || bad.title) + ')');
  const todos = [...$('edit-todos').children]
    .map((li) => ({ id: li.dataset.id, text: li.querySelector('.todo-text').value.trim(), done: li.querySelector('input[type="checkbox"]').checked }))
    .filter((t) => t.text);
  return { tags, links, note: $('edit-note').value, todos }; // no `pinned`: the stored pin is kept
}

async function saveEdit(ev) {
  ev.preventDefault();
  const btn = $('edit-save');
  btn.disabled = true;
  try {
    const fields = collectMeta();
    await updateMeta(editKey, (m) => Object.assign(m, fields));
    setStatus('meta', null);
    $('edit-dialog').close();
  } catch (e) {
    setStatus('edit', e);
  } finally {
    btn.disabled = false;
  }
}

// ---------- Tabs ----------
const TABS = ['projects', 'system'];
function showTab(name) {
  TABS.forEach((t) => {
    $('tab-' + t).setAttribute('aria-selected', String(t === name));
    $('tab-' + t).tabIndex = t === name ? 0 : -1; // roving tabindex
    $('view-' + t).hidden = t !== name;
  });
}

function tabKey(e) {
  const i = TABS.findIndex((t) => $('tab-' + t) === e.target);
  if (i < 0) return;
  const n = TABS.length;
  const j = { ArrowLeft: (i + n - 1) % n, ArrowRight: (i + 1) % n, Home: 0, End: n - 1 }[e.key];
  if (j === undefined) return;
  e.preventDefault();
  showTab(TABS[j]);
  $('tab-' + TABS[j]).focus();
}

async function openPath(path, app) {
  try { await api('POST', '/api/open', { path, app }); setStatus('repos', null); }
  catch (e) { setStatus('repos', e); }
}

async function loadRepos() {
  if (fetching) return; // Fetch all returns fresh data itself
  const v = ++reposVersion;
  const data = await api('GET', '/api/repos');
  if (fetching || v !== reposVersion) return; // a Fetch all started meanwhile: its result wins
  repos = data;
  renderProjects();
}

async function fetchAll() {
  const btn = $('repos-fetch');
  btn.disabled = true;
  btn.querySelector('.spinner').hidden = false;
  fetching = true;
  reposVersion++;
  try {
    repos = await api('POST', '/api/repos/fetch');
    renderProjects();
    setStatus('repos', null);
  } catch (e) {
    setStatus('repos', e);
  } finally {
    fetching = false;
    btn.disabled = false;
    btn.querySelector('.spinner').hidden = true;
  }
}

// ---------- Docker ----------
async function loadDocker() {
  const list = await api('GET', '/api/docker');
  const rows = list.map((c) => {
    const running = c.state === 'running' || c.state === 'paused' || c.state === 'restarting';
    const acts = el('td', 'nowrap');
    acts.append(
      button('Start', () => dockerAction(c.id, 'start', acts), running),
      button('Stop', () => dockerAction(c.id, 'stop', acts), !running),
      button('Restart', () => dockerAction(c.id, 'restart', acts), !running),
      button('Logs', () => showLogs(c)),
    );
    const cls = c.state === 'running' ? 'ok' : c.state === 'exited' || c.state === 'dead' ? 'bad' : 'warn';
    return trWith(
      el('td', 'strong', c.name),
      el('td', 'ellipsis', c.image),
      tdWith(badge(c.state, cls)),
      el('td', null, c.status),
      el('td', 'small', c.ports || '-'),
      acts,
    );
  });
  if (!rows.length) rows.push(emptyRow(6, 'No containers'));
  $('docker-body').replaceChildren(...rows);
}

async function dockerAction(id, action, cell) {
  cell.querySelectorAll('button').forEach((b) => { b.disabled = true; });
  let err = null;
  try { await api('POST', '/api/docker/' + encodeURIComponent(id) + '/' + action); }
  catch (e) { err = e; }
  await refreshDocker(); // refresh first, so its status update cannot wipe the action error
  if (err) setStatus('docker', err);
}

async function showLogs(c) {
  const dlg = $('logs-dialog');
  $('logs-title').textContent = 'Logs: ' + c.name;
  $('logs-pre').textContent = 'Loading...';
  setStatus('logs', null);
  if (!dlg.open) dlg.showModal();
  try {
    const d = await api('GET', '/api/docker/' + encodeURIComponent(c.id) + '/logs?tail=200');
    $('logs-pre').textContent = d.lines || '(no output)';
  } catch (e) {
    $('logs-pre').textContent = '';
    setStatus('logs', e);
  }
}

// ---------- Ports ----------
let ports = [];

function renderPorts() {
  const q = $('ports-filter').value.trim().toLowerCase();
  const rows = ports
    .filter((p) => !q || [p.port, p.address, p.pid, p.process].some((v) => v !== null && String(v).toLowerCase().includes(q)))
    .sort((a, b) => a.port - b.port)
    .map((p) => trWith(
      el('td', 'strong', p.port),
      el('td', null, p.address),
      el('td', null, p.pid === null ? '-' : p.pid),
      el('td', null, p.process || '-'),
    ));
  if (!rows.length) rows.push(emptyRow(4, ports.length ? 'No matching ports' : 'No listening ports'));
  $('ports-body').replaceChildren(...rows);
}

async function loadPorts() {
  ports = await api('GET', '/api/ports');
  renderPorts();
}

// ---------- Scripts ----------
async function loadScripts() {
  const list = await api('GET', '/api/scripts');
  const items = list.map((s) => {
    const li = el('li');
    const info = el('div');
    info.append(el('div', 'strong', s.name), el('div', 'muted small', s.cwd));
    const btn = button('Run', () => runScript(s, btn));
    li.append(info, btn);
    return li;
  });
  if (!items.length) items.push(el('li', 'muted', 'No scripts configured'));
  $('scripts-body').replaceChildren(...items);
}

async function runScript(s, btn) {
  btn.disabled = true;
  btn.textContent = 'Running...';
  $('script-output').hidden = false;
  $('script-meta').textContent = s.name + ': running...';
  $('script-stdout').textContent = '';
  $('script-stderr').textContent = '';
  try {
    const r = await api('POST', '/api/scripts/' + encodeURIComponent(s.id) + '/run');
    $('script-meta').textContent = s.name + ' | exit code ' + r.exit_code + ' | ' + Number(r.duration).toFixed(2) + 's';
    $('script-meta').classList.toggle('err', r.exit_code !== 0);
    $('script-stdout').textContent = r.stdout;
    $('script-stderr').textContent = r.stderr;
    setStatus('scripts', null);
  } catch (e) {
    $('script-meta').textContent = s.name + ': ' + errText(e);
    $('script-meta').classList.add('err');
    setStatus('scripts', e);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run';
  }
}

// ---------- Table helpers ----------
function tdWith(child) { const td = el('td'); td.append(child); return td; }
function trWith(...cells) { const tr = el('tr'); tr.append(...cells); return tr; }
function emptyRow(span, text) {
  const td = el('td', 'muted empty', text);
  td.colSpan = span;
  return trWith(td);
}

// ---------- Start ----------
$('repos-filter').addEventListener('input', renderProjects);
$('repos-dirty').addEventListener('change', renderProjects);
$('repos-fetch').addEventListener('click', fetchAll);
$('ext-refresh').addEventListener('click', () => {
  ext.github.force = ext.vercel.force = true;
  refreshGitHub();
  refreshVercel();
});
$('tab-projects').addEventListener('click', () => showTab('projects'));
$('tab-system').addEventListener('click', () => showTab('system'));
document.querySelector('[role="tablist"]').addEventListener('keydown', tabKey);
$('edit-dialog').addEventListener('close', restoreFocus);
$('detail-dialog').addEventListener('close', restoreFocus);
$('edit-form').addEventListener('submit', saveEdit);
$('edit-cancel').addEventListener('click', () => $('edit-dialog').close());
$('edit-add-link').addEventListener('click', () => $('edit-links').append(linkRow({ title: '', url: '' })));
$('edit-add-todo').addEventListener('click', addTodo);
$('edit-todo-new').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); addTodo(); } // Enter adds a task instead of submitting
});
$('banner-reload').addEventListener('click', () => location.reload());
$('ports-filter').addEventListener('input', renderPorts);

poll('system', loadSystem, 3000);
poll('ports', loadPorts, 10000);
const refreshDocker = poll('docker', loadDocker, 10000);
poll('repos', loadRepos, 30000);
// Meta is only changed by this page: load once (retry when it failed), then updated from PUT responses.
poll('meta', loadMeta, 30000);
const refreshGitHub = poll('github', loadExt('github'), 180000);
const refreshVercel = poll('vercel', loadExt('vercel'), 180000);
// Scripts list is static config: load once (retry when it failed).
poll('scripts', async () => { if (!$('scripts-body').children.length) await loadScripts(); }, 30000);
