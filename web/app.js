'use strict';

const app = document.querySelector('#app');
const dialog = document.querySelector('#dialog');
const demoMode = typeof window.contextOSDemo === 'function';
const desktopOnly = new Set(['add', 'edit', 'new-project', 'undo', 'redo', 'settings', 'save',
  'restore', 'teleport', 'open-resource', 'refresh-priorities']);
const notifications = document.querySelector('#notifications');
const state = { projects: [], workspaceId: '', tab: 'workspace', picks: new Map(),
  runs: new Map(), jobs: new Map(), collapsed: new Set(), queries: new Map(), connected: true,
  activity: new Map(), activityPicks: new Map(), timelines: new Map(), preview: null, dialogTrigger: null,
  sidePage: null, sideCleanup: null };

const icons = {
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  equal: '<path d="M5 9h14M5 15h14"/>',
  save: '<path d="M5 4h12l3 3v13H4V4h1zm3 0v6h8V4m-8 16v-6h8v6"/>',
  tree: '<path d="M5 4v13h4M5 9h4M10 6h9v6h-9zm0 8h9v6h-9z"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  code: '<path d="m8 6-6 6 6 6m8-12 6 6-6 6m-3-14-2 16"/>',
  terminal: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m7 9 3 3-3 3m6 0h4"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18m-9-9c4 4 4 14 0 18m0-18c-4 4-4 14 0 18"/>',
  document: '<path d="M6 3h8l4 4v14H6zM14 3v5h4m-9 5h6m-6 4h6"/>',
  edit: '<path d="m13 6 5 5M5 19l4-1L20 7l-4-4L5 14z"/>',
  undo: '<path d="m8 5-5 5 5 5m-5-5h12a5 5 0 0 1 0 10"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2 6M20 4v7h-7"/>',
  redo: '<path d="m16 5 5 5-5 5m5-5H9a5 5 0 0 0 0 10"/>',
  folder: '<path d="M3 6h7l2 2h9v12H3z"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
  play: '<path d="M8 5v14l11-7z"/>',
  pause: '<path d="M8 5v14M16 5v14"/>',
  back: '<path d="M5 5v14M19 5 9 12l10 7z"/>',
  next: '<path d="M19 5v14M5 5l10 7-10 7z"/>',
  heap: '<circle cx="12" cy="5" r="3"/><circle cx="5" cy="18" r="3"/><circle cx="19" cy="18" r="3"/><path d="M12 8v3H5v4m7-4h7v4"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
  diff: '<path d="M5 8h7M8.5 4.5v7M5 17h7m3-9h4m-4 9h4"/>',
  import: '<path d="M12 3v12m-4-4 4 4 4-4M5 16v5h14v-5"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  frame: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 9h18M7 6.5h.01m3 0h.01"/>',
  monitor: '<rect x="3" y="4" width="18" height="13" rx="3"/><path d="M12 17v4m-4 0h8"/>',
  eye: '<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="2.5"/>',
  pulse: '<path d="M2 12h5l3-6 4 12 3-6h5"/>',
  spark: '<path d="M12 2 9.5 9.5 2 12l7.5 2.5L12 22l2.5-7.5L22 12l-7.5-2.5L12 2z"/>',
  moon: '<path d="M20 15a8 8 0 0 1-11-11A8.5 8.5 0 1 0 20 15z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5"/>',
  outside: '<path d="M14 4h6v6m0-6-9 9m8-1v7H5V5h7"/>',
  timeline: '<path d="M7 5v14m0-14h5m-5 7h5m-5 7h5"/><circle cx="15" cy="5" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="15" cy="19" r="2"/>',
  zap: '<path d="m13 2-9 12h7l-1 8 10-12h-7l1-8z"/>',
  status: '<circle cx="12" cy="12" r="9"/><path d="m8 12 2.5 2.5L16 9"/>',
  snapshot: '<path d="M3 12h5m8 0h5"/><circle cx="12" cy="12" r="3"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
};
const kinds = {
  editor: { label: 'VS Code folder', icon: 'code', priority: 100, placeholder: 'C:\\Projects\\Vigilant' },
  tab: { label: 'Browser tab', icon: 'globe', priority: 55, placeholder: 'https://example.com' },
  pdf: { label: 'PDF document', icon: 'document', priority: 30, placeholder: 'C:\\Projects\\Vigilant\\paper.pdf' },
  terminal: { label: 'Terminal folder', icon: 'terminal', priority: 75, placeholder: 'C:\\Projects\\Vigilant\\backend' },
  application: { label: 'Windows app', icon: 'monitor', priority: 60, placeholder: 'C:\\Program Files\\YourApp\\YourApp.exe' },
  document: { label: 'Word document', icon: 'document', priority: 30, placeholder: 'C:\\Projects\\notes.docx' },
  'editor-file': { label: 'VS Code file tab', icon: 'code', priority: 70, placeholder: 'C:\\Projects\\Vigilant\\app.py' },
  explorer: { label: 'File Explorer folder', icon: 'folder', priority: 55, placeholder: 'C:\\Projects\\Vigilant' },
};
const groupIcons = { Code: 'code', Browser: 'globe', Documents: 'document', Apps: 'monitor' };
const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
const sessionClock = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit', second: '2-digit' });
const timelineDate = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric' });

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
}

function icon(name, extra = '') {
  return `<svg class="icon ${extra}" data-icon="${name}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
}

function action(name, label, iconName, classes = '', attributes = '') {
  if (demoMode && desktopOnly.has(name)) return '';
  return `<button type="button" class="button ${classes}" data-action="${name}" ${attributes}>${iconName ? icon(iconName, 'small') : ''}${escapeHtml(label)}</button>`;
}

function iconAction(name, label, iconName, attributes = '') {
  return action(name, '', iconName, 'flat icon-button', `aria-label="${escapeHtml(label)}" title="${escapeHtml(label)}" ${attributes}`);
}

function count(value, noun, plural = `${noun}s`) { return `${value} ${value === 1 ? noun : plural}`; }
function localDate(at) { return dateFormat.format(new Date(at)); }
function workspace() { return state.projects.find(item => item.id === state.workspaceId); }
function resources(item) { return item.tree.children.flatMap(group => group.children); }
function typeIcon(kind) { return `<span class="type-icon type-${kind}">${icon(kinds[kind].icon, 'small')}</span>`; }
function disabled(condition) { return condition ? 'disabled' : ''; }

function selection(item) {
  const picks = state.picks.get(item.id) || {};
  const present = at => item.snapshots.some(saved => saved.at === at);
  if (!present(picks.selected)) picks.selected = item.snapshots[0]?.at;
  if (!present(picks.before)) picks.before = item.snapshots[1]?.at;
  if (!present(picks.after)) picks.after = item.snapshots[0]?.at;
  state.picks.set(item.id, picks);
  return picks;
}

function markConnection(connected) {
  if (state.connected === connected) return;
  state.connected = connected;
  const label = document.querySelector('#helper-status');
  if (label) {
    label.classList.toggle('offline', !connected);
    label.innerHTML = helperStatus();
  }
}

function helperStatus() {
  if (demoMode) return `${icon('eye', 'small')}<span>Public demo</span>`;
  return `${icon(state.connected ? 'status' : 'info', 'small')}<span>Helper ${state.connected ? 'connected' : 'disconnected'}</span>`;
}

async function api(path, data) {
  if (demoMode) return window.contextOSDemo(path, data);
  let response;
  try {
    response = await fetch(`/api/${path}`, data === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
    });
  } catch {
    markConnection(false);
    throw new Error('The local helper is offline. Restart ContextOS to reconnect.');
  }
  markConnection(true);
  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error('The local helper returned an unexpected response. Restart ContextOS and try again.');
  }
  if (!response.ok) {
    const error = new Error(result.error || 'The request could not be completed.');
    if (result.code === 'snapshot_unavailable' && result.latest) error.latest = result.latest;
    throw error;
  }
  return result;
}

function toast(message, error = false) {
  const inline = error && dialog.open ? dialog.querySelector('.dialog-feedback') : null;
  if (inline) {
    inline.hidden = false;
    inline.textContent = message;
    return;
  }
  const node = document.createElement('div');
  node.className = `toast${error ? ' error' : ''}`;
  node.textContent = message;
  while (notifications.childElementCount >= 2) notifications.firstElementChild.remove();
  notifications.append(node);
  setTimeout(() => node.remove(), 3800);
}

function setWorkspace(id) {
  state.workspaceId = id;
  localStorage.setItem('contextos-workspace', id);
}

function changeTheme(button) {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  localStorage.setItem('contextos-theme', next);
  updateTheme(next);
  syncThemeButton(button);
}

function syncThemeButton(button = document.querySelector('[data-action="theme"]')) {
  if (!button) return;
  const dark = document.documentElement.dataset.theme === 'dark';
  const label = dark ? 'Switch to light theme' : 'Switch to dark theme';
  button.innerHTML = `${icon(dark ? 'sun' : 'moon', 'small')}<span>${dark ? 'Light' : 'Dark'}</span>`;
  button.setAttribute('aria-label', label);
  button.title = label;
}

new MutationObserver(() => syncThemeButton()).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

function setState(payload) {
  state.mac = payload.platform === 'darwin';
  if (state.mac) {
    kinds.application.label = 'Mac app';
    kinds.application.placeholder = '/Applications/YourApp.app';
    kinds.explorer.label = 'Finder folder';
    for (const kind of Object.values(kinds)) {
      if (kind.placeholder.startsWith('C:\\')) {
        kind.placeholder = '/Users/me/' + kind.placeholder.slice(3).replaceAll('\\', '/');
      }
    }
  }
  state.protection = payload.protection;
  state.captureInstalled = payload.capture_installed;
  state.projects = payload.projects;
  if (!workspace()) {
    const saved = localStorage.getItem('contextos-workspace');
    setWorkspace(state.projects.find(item => item.id === saved)?.id || state.projects[0].id);
  }
}

function sidebar() {
  const labActive = state.sidePage?.kind === 'lab';
  const vaultActive = state.sidePage?.kind === 'vault';
  return `<aside class="sidebar" aria-label="Workspaces">
    <div class="brand">
      <img class="brand-logo logo-light" src="/logo-light.png" alt="ContextOS">
      <img class="brand-logo logo-dark" src="/logo-dark.png" alt="ContextOS">
      <strong>Context<span class="brand-os">OS</span></strong>
    </div>
    <div class="workspace-picker"><select id="workspace-picker" aria-label="Switch workspace">${state.projects.map(item =>
      `<option value="${item.id}" ${state.workspaceId === item.id ? 'selected' : ''}>${escapeHtml(item.name)}</option>`).join('')}</select></div>
    <div class="sidebar-heading"><span class="eyebrow">Workspaces</span>${iconAction('new-project', 'New workspace', 'plus')}</div>
    <div class="workspace-list">${state.projects.map(item => {
      const current = state.workspaceId === item.id;
      const initials = item.name.trim().split(/\s+/).slice(0, 2).map(word => Array.from(word)[0]).join('').toUpperCase();
      return `<button type="button" class="workspace-choice${current ? ' current' : ''}" data-action="workspace" data-id="${item.id}" aria-pressed="${current}">
        <span class="workspace-icon">${escapeHtml(initials)}</span><span><strong>${escapeHtml(item.name)}</strong><small>${count(item.snapshots.length, 'snapshot')}</small></span>
      </button>`;
    }).join('')}</div>
    <div class="sidebar-tail">
      ${action('restore-lab', 'Restore lab', 'heap', `flat${labActive ? ' nav-active' : ''}`, `aria-pressed="${labActive}"`)}
      ${demoMode ? '' : action('open-recovery', 'Offline recovery', 'lock', `flat${vaultActive ? ' nav-active' : ''}`, `aria-pressed="${vaultActive}"`)}
      ${demoMode ? '' : action('protection', protectionLabel(), 'lock', 'flat') + action('setup-check', 'Setup & demo', 'zap', 'flat')}
      ${action('structures', 'Data structures', 'tree', 'flat')}
    </div>
  </aside>`;
}

function openSidePage(kind, full = false) {
  if (dialog.open) dialog.close();
  const prevWidth = state.sidePage?.widthPct || 58;
  state.sidePage = { kind, full, widthPct: prevWidth };
  render();
  const stage = app.querySelector('.workspace-stage');
  if (stage && !reducedMotion.matches) {
    requestAnimationFrame(() => stage.classList.add('side-ready'));
  } else {
    stage?.classList.add('side-ready');
  }
}

function closeSidePage() {
  state.sideCleanup?.();
  state.sideCleanup = null;
  state.sidePage = null;
  render();
}

function bindSideResizer() {
  const handle = app.querySelector('.pane-resizer');
  const stage = app.querySelector('.workspace-stage');
  if (!handle || !stage || !state.sidePage) return;
  const MIN_MAIN_PX = 460;
  const MIN_SIDE_PX = 360;
  const clampWidth = rawPct => {
    const width = stage.getBoundingClientRect().width;
    if (width <= MIN_MAIN_PX + MIN_SIDE_PX) return 50;
    const minPct = (MIN_SIDE_PX / width) * 100;
    const maxPct = Math.min(64, ((width - MIN_MAIN_PX) / width) * 100);
    return Math.max(minPct, Math.min(maxPct, rawPct));
  };
  let dragging = false;
  if (!state.sidePage.full) {
    state.sidePage.widthPct = clampWidth(state.sidePage.widthPct);
    stage.style.setProperty('--side-width', `${state.sidePage.widthPct}%`);
  }
  handle.addEventListener('pointerdown', event => {
    if (state.sidePage.full) return;
    dragging = true;
    handle.setPointerCapture(event.pointerId);
    stage.classList.add('resizing');
    event.preventDefault();
  });
  handle.addEventListener('pointermove', event => {
    if (!dragging || !state.sidePage) return;
    const rect = stage.getBoundingClientRect();
    const rawPct = ((rect.right - event.clientX) / Math.max(1, rect.width)) * 100;
    const clamped = clampWidth(rawPct);
    state.sidePage.widthPct = clamped;
    stage.style.setProperty('--side-width', `${clamped}%`);
  });
  const end = () => {
    if (!dragging) return;
    dragging = false;
    stage.classList.remove('resizing');
  };
  handle.addEventListener('pointerup', end);
  handle.addEventListener('pointercancel', end);
  const onResize = () => {
    if (!state.sidePage || state.sidePage.full || !stage.isConnected) return;
    const next = clampWidth(state.sidePage.widthPct);
    state.sidePage.widthPct = next;
    stage.style.setProperty('--side-width', `${next}%`);
  };
  window.addEventListener('resize', onResize);
  const prevCleanup = state.sideCleanup;
  state.sideCleanup = () => {
    window.removeEventListener('resize', onResize);
    prevCleanup?.();
  };
}

function isPackagedApp(item) {
  return item.kind === 'application' && item.target.startsWith('shell:AppsFolder\\');
}

function resourceRow(item, project) {
  const target = escapeHtml(item.target);
  const parts = item.target.split(/[\\/]/);
  const displayTarget = isPackagedApp(item) ? 'Windows Start menu'
    : item.kind === 'tab' ? item.target.replace(/^https?:\/\//i, '').replace(/\/$/, '')
    : item.target.length > 60 ? `…\\${parts.slice(-2).join('\\')}` : item.target;
  return `<div class="resource-row" data-resource-id="${item.id}">
    <div class="resource-name">${typeIcon(item.kind)}<div><strong title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</strong>
      <span class="target" title="${target}">${escapeHtml(displayTarget)}</span></div></div>
    <span class="row-priorities">${priorityLabel(item, project)}</span>
    <span class="resource-kind">${kinds[item.kind].label}</span>
    ${actionsMenu(`Actions for ${item.name}`, action('resource-activity', 'Activity', 'pulse', 'flat', `data-id="${item.id}" aria-label="Activity for ${escapeHtml(item.name)}"`)
      + action('inspect-resource', 'Preview', 'eye', 'flat', `data-id="${item.id}" aria-label="Preview ${escapeHtml(item.name)}"`)
      + action('edit', 'Edit', 'edit', 'flat', `data-id="${item.id}" aria-label="Edit ${escapeHtml(item.name)}"`))}
  </div>`;
}

function actionsMenu(label, actions) {
  return `<details class="actions-menu" name="dashboard-actions"><summary aria-label="${escapeHtml(label)}" title="${escapeHtml(label)}">${icon('more', 'small')}</summary>
    <div class="actions-menu-content"><span class="menu-highlight" aria-hidden="true"></span>${actions}</div></details>`;
}

function priorityLabel(item, project) {
  if (item.priority_locked) return `<span class="priority" title="Priority locked" aria-label="Locked priority ${item.priority}">${icon('lock', 'small')}${item.priority}</span>`;
  const score = project.priorities?.scores[item.id];
  return `<span class="priority${item.priority >= 75 ? ' high' : ''}" aria-label="Assigned priority ${item.priority}">${item.priority}</span>${Number.isInteger(score) ? `<span class="priority suggested" title="Suggested priority from ${escapeHtml(project.priorities.method)}" aria-label="Suggested priority ${score}">${icon('spark', 'small')}${score}</span>` : ''}`;
}

function prioritySummary(item) {
  const data = item.priorities;
  return data ? `<span>${escapeHtml(data.method)} · updated ${escapeHtml(sessionClock.format(new Date(data.at)))}</span>`
    : '<span>Priority suggestions haven’t been calculated.</span>';
}

function resourcePanel(item) {
  const query = state.queries.get(item.id) || '';
  return `<section class="panel resources" aria-labelledby="resources-title">
    <div class="panel-heading"><div><h2 id="resources-title">Resources</h2><p id="resource-count" aria-live="polite"></p></div>
      ${action('add', 'Add resource', 'plus')}
    </div>
    <div class="capture-tools">
      <div class="button-group">${action('capture-windows', 'Open windows', 'monitor')}${action('import', 'Import tabs', 'import')}</div>
      <div class="button-group">${iconAction('undo', 'Undo edit', 'undo', disabled(!item.undo))}${iconAction('redo', 'Redo edit', 'redo', disabled(!item.redo))}</div>
    </div>
    <div class="resource-search"><label>${icon('search', 'small')}<input type="search" id="resource-search" aria-label="Find a resource" aria-keyshortcuts="Control+k Meta+k" placeholder="Find a resource…" value="${escapeHtml(query)}"><kbd aria-hidden="true">${/Mac/i.test(navigator.platform) ? '⌘ K' : 'Ctrl K'}</kbd></label></div>
    <div id="resource-groups"></div>
    <div class="priority-toolbar"><span id="priority-summary" role="status">${prioritySummary(item)}</span>${action('refresh-priorities', 'Refresh priorities', 'spark', 'flat', disabled(!resources(item).length))}</div>
  </section>`;
}

function refreshResourceFilter(item) {
  const found = document.querySelector('#resource-groups');
  if (!found) return;
  const query = (state.queries.get(item.id) || '').trim().toLowerCase();
  const groups = item.tree.children.map(group => ({ ...group, children: query ? group.children.filter(resource =>
    `${resource.name} ${resource.target} ${kinds[resource.kind].label} ${group.name}`.toLowerCase().includes(query)
  ) : group.children }));
  const matches = groups.reduce((total, group) => total + group.children.length, 0);
  document.querySelector('#resource-count').textContent = query
    ? `${count(matches, 'match', 'matches')} of ${count(resources(item).length, 'resource')}`
    : `${count(matches, 'resource')} in the working copy`;
  const visibleGroups = groups.filter(group => group.children.length || (!query && group.name !== 'Apps'));
  found.innerHTML = (query && matches === 0) ? '<p class="empty">No matching resources.</p>' : visibleGroups.map(group => {
      const collapsed = !query && state.collapsed.has(`${item.id}:${group.name}`);
      return `<details class="resource-group" data-group="${group.name}" ${collapsed ? '' : 'open'}>
        <summary>${icon('chevron', 'chevron small')}${icon(groupIcons[group.name], 'small')}${group.name}<span class="group-count">${group.children.length}</span></summary>
        ${group.children.length ? group.children.map(resource => resourceRow(resource, item)).join('') : '<p class="empty group">No resources in this group.</p>'}
      </details>`;
    }).join('');
}

function snapshotsPanel(item) {
  const selected = selection(item).selected;
  const recent = item.snapshots.slice(0, 5);
  const selectedSnapshot = item.snapshots.find(saved => saved.at === selected);
  if (selectedSnapshot && !recent.includes(selectedSnapshot)) recent.push(selectedSnapshot);
  return `<section class="panel snapshots" aria-labelledby="snapshots-title">
    <div class="panel-heading"><h2 id="snapshots-title">Snapshots</h2>${icon('clock', 'small')}<p>${item.snapshots.length ? count(item.snapshots.length, 'saved version') : 'Save a snapshot to start the timeline.'}</p></div>
    ${item.snapshots.length ? `<div class="snapshot-list">${recent.map(saved => `
      <button type="button" class="snapshot${saved.at === selected ? ' selected' : ''}" data-action="pick" data-at="${saved.at}" aria-pressed="${saved.at === selected}">
        ${icon('snapshot', 'small')}<span class="snapshot-text"><span class="snapshot-name" title="${escapeHtml(saved.name)}">${escapeHtml(saved.name)}</span>
        <small>${localDate(saved.at)} · ${count(saved.count, 'resource')}${saved.source === 'Automatic' ? ' · Auto' : ''}${saved.attempted ? ' · ' + saved.offline + '/' + saved.attempted + ' offline' : ''}</small></span>${saved.at === selected ? icon('check', 'small') : ''}
      </button>`).join('')}</div>
      <div class="snapshot-actions">
        ${action('preview', 'Preview', 'eye', '', `aria-label="Preview restore order" ${disabled(anyRestoreRunning())}`)}
        ${action('restore', 'Restore', 'play', 'primary', disabled(anyRestoreRunning()))}
        ${actionsMenu('More snapshot actions', action('inspect-snapshot', 'Inspect snapshot', 'eye', 'flat')
          + action('load', 'Load working copy', 'arrow', 'flat')
          + action('teleport', 'Teleport to latest', 'zap', 'flat', `data-at="latest" ${disabled(anyRestoreRunning())}`))}
      </div>
      ${demoMode ? '' : `<button type="button" class="button vault-entry" data-action="vault" aria-haspopup="dialog">
        ${icon('lock', 'small')}<span>Offline recovery</span>
        ${selectedSnapshot?.attempted ? `<small>${selectedSnapshot.offline}/${selectedSnapshot.attempted}</small>` : ''}
        ${icon('arrow', 'small')}</button>`}` : ''}
  </section>`;
}

function repairActions(item, run, step) {
  if (demoMode || !run.preview || run.status !== 'Complete' || step.outcome !== 'Missing') return '';
  const saved = step.resource;
  const current = resources(item).find(row => row.id === saved.id);
  const attrs = `data-id="${escapeHtml(saved.id)}"`;
  if (current && ['target', 'kind', 'viewer'].some(key => current[key] !== saved[key])) {
    return `<small>Working copy differs</small>${action('open-current', 'Open working copy', 'play', 'flat repair-link', attrs)}`;
  }
  return action('locate', 'Locate replacement', 'folder', 'flat repair-link', attrs);
}

function locateReplacement(item, id) {
  const run = state.runs.get(item.id);
  const saved = run.steps.find(step => step.resource.id === id).resource;
  const add = !resources(item).some(row => row.id === id);
  const picker = { application: 'pick-application', pdf: 'pick-document', document: 'pick-document',
    'editor-file': 'pick-editor-file' }[saved.kind] || 'pick-folder';
  const form = openDialog('Locate replacement', `
    <div class="repair-original"><strong>${escapeHtml(saved.name)}</strong>
      <small>${escapeHtml(saved.target)}</small></div>
    <label class="field">Replacement path<input name="target" required maxlength="4096"
      value="${escapeHtml(saved.target)}" spellcheck="false" autofocus></label>
    <div class="button-group">${action('browse-replacement', 'Browse', 'folder')}</div>
    ${saved.viewer ? `<label class="check-field"><input type="checkbox" name="default_viewer"> Use the system default instead of ${escapeHtml(saved.viewer)}</label>` : ''}
    <p>${add ? 'This adds the item back to' : 'This updates only'} the working copy. Save a new snapshot to restore from this path. Earlier snapshots stay unchanged.</p>`,
    formButtons(add ? 'Add to working copy' : 'Update working copy'));
  const browse = form.querySelector('[data-action="browse-replacement"]');
  browse.addEventListener('click', async () => {
    browse.disabled = true;
    try {
      const result = await api(picker, { workspace: item.id });
      if (result.selected && form.isConnected) {
        form.elements.target.value = result.target;
        form.querySelector('.form-error').hidden = true;
        form.querySelector('.dialog-feedback').hidden = true;
        form.elements.target.focus();
      }
    } catch (error) {
      if (form.isConnected) toast(error.message, true);
    } finally { browse.disabled = false; }
  });
  submitForm(form, async fields => {
    setState(await api('relink', { workspace: item.id, at: run.at, id, add, target: fields.target,
      default_viewer: fields.default_viewer === 'on' }));
    render();
    toast('Working copy updated. Save a snapshot to keep this version.');
    state.dialogTrigger = { action: 'open-current', id };
  });
}

// Preserve the requested action and pin confirmation to the exact timestamp shown.
function confirmLatest(item, error, mode) {
  const { name, at, count: total } = error.latest;
  const labels = { preview: 'Preview latest', restore: 'Restore latest', load: 'Load latest', teleport: 'Teleport to latest' };
  const consequences = {
    preview: 'Check the latest snapshot without opening anything.',
    restore: 'Open the resources from this snapshot.',
    load: 'Replace the working copy with this snapshot.',
    teleport: 'Replace the working copy and open the resources from this snapshot.',
  };
  const form = openDialog('Snapshot unavailable', `<p>The selected snapshot is unavailable. The latest saved version is</p>
    <div class="repair-original"><strong>${escapeHtml(name)}</strong><small>${localDate(at)} · ${count(total, 'resource')}</small></div>
    <p>${consequences[mode]}</p>`, formButtons(labels[mode]));
  submitForm(form, async () => {
    const payload = await api('state');
    const fresh = payload.projects.find(project => project.id === item.id);
    if (!fresh?.snapshots.some(snapshot => snapshot.at === at)) throw new Error('This version is no longer available. Refresh the dashboard.');
    const route = mode === 'preview' ? 'restore' : mode;
    const result = await api(route, { workspace: item.id, at, preview: mode === 'preview' });
    setState(mode === 'load' ? result : result.state || payload);
    selection(fresh).selected = at;
    dialog.close();
    if (mode === 'load') {
      state.tab = 'workspace';
      render();
      toast('Snapshot loaded into the working copy.');
    } else await followRestore(fresh, result.run || result, mode === 'preview');
  });
}

function restoreContent(item) {
  const run = state.runs.get(item.id);
  if (!run) return '<p class="empty">Select a snapshot to preview or run its restore order. Higher priorities open first.</p>';
  const complete = run.status !== 'Running';
  const failed = run.steps.filter(step => step.outcome === 'Failed').length;
  const missing = run.steps.filter(step => step.outcome === 'Missing').length;
  const stopped = run.status === 'Stopped';
  const label = stopped ? 'Stopped' : !complete && run.stopping ? 'Stopping…' : complete && failed ? `${failed} failed` : complete && missing ? `${missing} missing` : run.status;
  const options = !demoMode && (run.at || run.revision) ? `data-run="${run.id}"` : '';
  let control = '';
  if (options && !complete && !run.preview) {
    control = action('stop-restore', 'Stop pending', 'pause', '', options + ' ' + disabled(run.stopping));
  } else if (options && run.status === 'Complete' && run.preview && run.total > missing) {
    control = action('restore-available', missing ? 'Restore except missing' : 'Restore this snapshot', 'play', '', options);
  } else if (options && !run.preview && (stopped || (run.status === 'Complete' && failed))) {
    control = action('retry-restore', stopped ? 'Retry failed and pending' : 'Retry failed only', 'refresh', '', options);
  }
  return `<div class="restore-status"><strong>${run.preview ? 'Preview' : run.offline ? 'Offline recovery' : 'Restore'} · ${escapeHtml(label)}</strong><span>${run.steps.length}/${run.total} popped</span></div>
    <progress class="progress" value="${run.steps.length || Number(!run.total && complete)}" max="${run.total || 1}" aria-label="Restore progress"></progress>
    ${control ? `<div class="restore-control">${control}</div>` : ''}
    ${run.steps.length ? `<ol class="steps">${run.steps.map((step, index) => `<li class="step">
      <span class="step-number">${String(index + 1).padStart(2, '0')}</span>
      <span><strong>${escapeHtml(step.resource.name)}</strong><small class="${['Failed', 'Missing'].includes(step.outcome) ? 'failed' : ''}">${escapeHtml(step.message ? step.outcome + ' · ' + step.message : `${step.outcome} · ${step.remaining} left in heap`)}</small>${repairActions(item, run, step)}</span>
      <span class="priority${step.resource.priority >= 75 ? ' high' : ''}" aria-label="Priority ${step.resource.priority}">${step.resource.priority}</span>
    </li>`).join('')}</ol>` : ''}
    ${run.offline && complete ? action('vault-folder', 'Recovered files', 'folder', 'flat') : ''}
    <p class="lookup-note">${escapeHtml(run.name)}${run.at ? ' · AVL lookup visited ' + count(run.visits, 'node') : ''}</p>`;;
}

function restorePanel(item) {
  return `<section class="panel restore-panel" aria-labelledby="restore-title"><div class="panel-heading">
    ${icon('list', 'small')}<h2 id="restore-title">Restore order</h2>
    ${item.snapshots.length ? action('restore-lab', 'Restore lab', 'heap', 'flat') : ''}
  </div><div class="restore-body" id="restore-body">${restoreContent(item)}</div></section>`;
}

function snapshotOptions(item, selected) {
  return item.snapshots.map(saved => `<option value="${saved.at}" data-display-label="${escapeHtml(saved.name)}" ${saved.at === selected ? 'selected' : ''}>${escapeHtml(saved.name)} · ${localDate(saved.at)}</option>`).join('');
}

function compareSnapshotMeta(item, at) {
  const saved = item.snapshots.find(snapshot => snapshot.at === at);
  return saved ? `${localDate(saved.at)} · ${count(saved.count, 'resource')}` : '';
}

function compareContent(picks) {
  const result = picks.comparison;
  if (!result || result.before.at !== picks.before || result.after.at !== picks.after) return '<p class="empty">Looking up snapshots…</p>';
  const values = [
    ['Added', 'plus', result.added.length], ['Removed', 'minus', result.removed.length],
    ['Changed', 'edit', result.changed.length], ['Unchanged', 'equal', result.unchanged],
  ];
  const metrics = values.map(([label, glyph, value]) => `<div class="metric ${label.toLowerCase()}">${icon(glyph, 'small')}<strong>${value}</strong><span>${label}</span></div>`).join('');
  const line = (label, glyph, item, detail) => `<li class="diff-line ${label.toLowerCase()}"><span class="diff-icon">${icon(glyph, 'small')}</span><div><strong>${escapeHtml(item.name)}</strong><span class="diff-detail">${escapeHtml(detail)}</span></div><span class="diff-status">${label}</span></li>`;
  const added = result.added.map(item => line('Added', 'plus', item, item.target));
  const removed = result.removed.map(item => line('Removed', 'minus', item, item.target));
  const changed = result.changed.map(({ before, after, content, copy }) => {
    const changes = content ? ['Archived content changed'] : [];
    if (copy) changes.push(copy === 'added' ? 'Offline copy added' : 'No offline copy in this version');
    if (before.priority_locked !== after.priority_locked) changes.push(after.priority_locked ? 'Priority locked' : 'Priority unlocked');
    if (before.name !== after.name) changes.push(`Name: ${before.name} → ${after.name}`);
    if (before.priority !== after.priority) changes.push(`Priority: ${before.priority} → ${after.priority}`);
    if (before.viewer !== after.viewer || before.prefer_existing !== after.prefer_existing) changes.push('Document viewer changed');
    return line('Changed', 'edit', after, changes.join(' · '));
  });
  const rows = [...added, ...removed, ...changed];
  return `<div class="compare-metrics">${metrics}</div><div class="compare-changes"><h3>Resource changes</h3>
    ${rows.length ? `<ul class="diff-list">${rows.join('')}</ul>` : `<p class="compare-empty">${icon('check', 'small')}No differences between these snapshots.</p>`}</div>
    <p class="lookup-note compare-lookup">${icon('tree', 'small')}<span>AVL lookup · ${count(result.visits[0], 'node')} for Before · ${count(result.visits[1], 'node')} for After</span></p>`;
}

function snapshotSource(saved) {
  return `<span class="version-tag${saved.source === 'Automatic' ? ' automatic' : ''}">${icon(saved.source === 'Automatic' ? 'zap' : 'save', 'small')}${escapeHtml(saved.source)}</span>`;
}

function comparePanel(item) {
  const picks = selection(item);
  const picker = (field, label) => `<label class="field compare-pick ${field}"><span>${icon('layers', 'small')}${label}</span><select data-compare="${field}" aria-label="${label} snapshot">${snapshotOptions(item, picks[field])}</select><small>${escapeHtml(compareSnapshotMeta(item, picks[field]))}</small></label>`;
  return `<section class="panel comparison history-panel" aria-labelledby="compare-title">
    <div class="panel-heading history-heading"><span class="history-icon">${icon('diff')}</span><div><h2 id="compare-title">Compare snapshots</h2><p>Choose the two versions you want to compare.</p></div></div>
    ${item.snapshots.length < 2 ? '<p class="empty">Save at least two snapshots to compare your workspace.</p>' : `
      <div class="compare-pickers">
        ${picker('before', 'Before')}<span class="compare-arrow">${icon('arrow', 'small')}</span>${picker('after', 'After')}
      </div><div id="compare-result" aria-live="polite">${compareContent(picks)}</div>`}
  </section>`;
}

function timelineState(item) {
  const config = state.timelines.get(item.id) || { query: '', limit: 30 };
  state.timelines.set(item.id, config);
  return config;
}

function timelinePanel(item) {
  const config = timelineState(item);
  const newest = item.snapshots[0];
  return `<section class="panel timeline history-panel" aria-labelledby="timeline-title"><div class="panel-heading history-heading"><span class="history-icon">${icon('timeline')}</span><div><h2 id="timeline-title">Snapshot timeline</h2><p>Every saved version, newest first.</p></div></div>
    ${newest ? `<div class="timeline-latest"><span class="latest-icon">${icon('layers')}</span><div><span class="eyebrow">Latest snapshot</span><strong>${escapeHtml(newest.name)}</strong><small><time datetime="${newest.at}">${escapeHtml(localDate(newest.at))}</time> · ${count(newest.count, 'resource')}</small></div>${action('teleport', 'Teleport to latest', 'zap', 'primary', `data-at="latest" ${disabled(anyRestoreRunning())}`)}</div>
      <div class="resource-search"><label>${icon('search', 'small')}<input type="search" id="timeline-search" aria-label="Find a snapshot" placeholder="Filter by name, date, or source…" value="${escapeHtml(config.query)}"></label></div>
      <div id="timeline-flow"></div>` : '<p class="empty">Save a snapshot to start the timeline.</p>'}</section>`;
}

function refreshTimeline(item) {
  const target = document.querySelector('#timeline-flow');
  if (!target) return;
  const config = timelineState(item);
  const query = config.query.trim().toLowerCase();
  const entries = item.snapshots.map((saved, index) => ({ saved, index })).filter(({ saved }) =>
    `${saved.name} ${saved.at} ${localDate(saved.at)} ${saved.source} ${saved.ranking} ${saved.reason || ''}`.toLowerCase().includes(query));
  const picked = selection(item).selected;
  const days = new Map();
  for (const { saved, index } of entries.slice(0, config.limit)) {
    const day = timelineDate.format(new Date(saved.at));
    if (!days.has(day)) days.set(day, []);
    const previous = item.snapshots[index + 1];
    const current = saved.at === picked;
    const delta = saved.changes;
    const details = delta ? ['added', 'removed', 'changed'].filter(key => delta[key]).map(key => `${delta[key]} ${key}`).join(' · ') || 'No resource changes' : '';
    days.get(day).push(`<li class="timeline-node${current ? ' current' : ''}${saved.source === 'Automatic' ? ' automatic' : ''}">
      <span class="timeline-pin">${icon(index === 0 ? 'layers' : 'snapshot', 'small')}</span>
      <article><div class="timeline-node-top"><time datetime="${saved.at}" title="${saved.at}">${escapeHtml(sessionClock.format(new Date(saved.at)))}</time>${snapshotSource(saved)}${current ? '<span class="timeline-selection">Selected</span>' : ''}</div>
        <h3>${escapeHtml(saved.name)}</h3>
        <small class="timeline-meta">${count(saved.count, 'resource')} · ${escapeHtml(saved.ranking)} priorities</small>
        ${saved.reason ? `<small class="timeline-meta">${escapeHtml(saved.reason)}${details ? ' · ' + escapeHtml(details) : ''}</small>` : ''}
        <div class="timeline-node-bottom"><small class="timeline-connection">${icon('timeline', 'small')}${previous ? `Previous: ${escapeHtml(previous.name)}` : 'First saved version'}</small>
          <div class="button-group">${saved.attempted ? action('vault', 'Offline', 'lock', 'flat', `data-at="${saved.at}"`) : ''}${action('inspect-snapshot', 'Inspect', 'eye', 'flat', `data-at="${saved.at}"`)}${action('teleport', 'Teleport', 'zap', current ? 'primary' : '', `data-at="${saved.at}" ${disabled(anyRestoreRunning())}`)}</div></div>
      </article></li>`);
  }
  target.innerHTML = `${Array.from(days, ([day, nodes]) => `<section class="timeline-day"><h3>${escapeHtml(day)}</h3><ol class="timeline-nodes">${nodes.join('')}</ol></section>`).join('') || '<p class="empty">No snapshots match that filter.</p>'}${entries.length > config.limit ? `<div class="timeline-more">${action('more-snapshots', `Show 30 more (${entries.length - config.limit} remaining)`, '', '')}</div>` : ''}`;
}

function providerBadge(item) {
  if (item.settings.provider === 'ollama') return `${icon('spark', 'small')}Local Ollama`;
  if (item.settings.provider !== 'nvidia') return '';
  const labels = { connected: 'NVIDIA connected', unverified: 'NVIDIA key ready', missing: 'NVIDIA key needed', failed: 'NVIDIA needs attention' };
  return `${icon(item.provider?.state === 'connected' ? 'check' : 'spark', 'small')}${labels[item.provider?.state] || labels.unverified}`;
}

let session;
let lastPosition;
let positionWrite = Promise.resolve();

function rememberView(item) {
  if (!session) return;
  const { selected, before, after } = selection(item);
  const position = { workspace: item.id, tab: state.tab, selected, before, after };
  const key = JSON.stringify(position);
  if (lastPosition === key) return;
  lastPosition = key;
  positionWrite = positionWrite.then(() => api('session-position', position)).catch(() => {
    lastPosition = null;
    toast('Could not save your dashboard position.', true);
  });
}

function recoveryBanner() {
  if (!session?.recovery) return '';
  const target = state.projects.find(p => p.id === session.target);
  const interrupted = session.restore;
  const detail = interrupted ? 'A restore was interrupted. Review the remaining items before opening them.'
    : 'Your saved working copy is available. Review it before reopening apps and tabs.';
  return `<section class="session-banner" aria-label="Session recovery">
    <div><strong>ContextOS stopped unexpectedly</strong>
    <p>${target ? escapeHtml(target.name) + ' · ' + detail : 'The previous workspace is unavailable.'}</p></div>
    <div class="button-group">${target ? action('review-session', 'Review session', 'clock') : ''}
    ${action('dismiss-session', 'Dismiss', '', 'flat')}</div></section>`;
}

async function reviewSession() {
  const item = state.projects.find(p => p.id === session.target);
  const recovery = session.recovery;
  const record = session.restore;
  const saved = record?.at ? (await api('snapshot', { workspace: item.id, at: record.at })).snapshot : null;
  const rows = saved?.resources || resources(item);
  const pending = rows.filter(r => !record || record.pending?.includes(r.id)).sort((a, b) => b.priority - a.priority);
  const uncertain = rows.find(r => r.id === record?.uncertain);
  const changed = record && !saved && record.revision !== item.revision;
  const mode = record?.offline ? 'Recover offline' : 'Open';
  const form = openDialog('Review session', `
    <div class="repair-original"><strong>${escapeHtml(item.name)}</strong>
      <small>${saved ? escapeHtml(saved.name) + ' · ' + localDate(saved.at) : 'Last saved working copy'}</small></div>
    ${uncertain ? `<p>Check <strong>${escapeHtml(uncertain.name)}</strong> manually. It may already have opened and will be skipped.</p>` : ''}
    ${changed ? '<p>The working copy has changed. Close this dialog and check the current resources.</p>'
      : pending.length ? `<p>${record?.offline ? 'Offline recovery will skip websites without saved copies.' : 'These items will open in priority order. Websites may use the internet.'}</p>
        <ol class="steps session-items">${pending.map(r => `<li class="step">${typeIcon(r.kind)}
        <span><strong>${escapeHtml(r.name)}</strong><small>${escapeHtml(r.target)}</small></span>
        <span class="priority">${r.priority}</span></li>`).join('')}</ol>` : '<p>No remaining items to open.</p>'}`,
    pending.length && !changed ? formButtons(mode + ' · ' + count(pending.length, 'item')) : '');
  if (!pending.length || changed) return;
  submitForm(form, async () => {
    const run = await api('resume-session', { workspace: item.id, recovery, revision: item.revision });
    session.recovery = null;
    setWorkspace(item.id);
    if (saved) selection(item).selected = saved.at;
    dialog.close();
    await followRestore(item, run, false);
  });
}

function render() {
  const item = workspace();
  const pending = state.jobs.get(item.id) || 0;
  rememberView(item);
  const activeTab = state.tab;
  const latest = item.snapshots[0];
  const tab = (name, label, symbol) => `<button class="tab${activeTab === name ? ' active' : ''}" type="button" data-action="tab" data-tab="${name}" aria-pressed="${activeTab === name}">${icon(symbol, 'small')}${label}</button>`;
  app.className = '';
  app.setAttribute('aria-busy', 'false');
  state.sideCleanup?.();
  state.sideCleanup = null;
  const side = state.sidePage;
  const stageClass = side ? `workspace-stage side-open${side.full ? ' side-full' : ''}` : 'workspace-stage';
  const stageStyle = side && !side.full ? ` style="--side-width: ${side.widthPct}%"` : '';
  const sideTitle = side?.kind === 'lab' ? 'Restore lab' : 'Offline recovery';
  const sideHtml = side ? `
    <div class="pane-resizer" role="separator" aria-orientation="vertical" aria-label="Resize panel" title="Drag to resize"></div>
    <section class="side-page" aria-label="${sideTitle}" data-side-kind="${side.kind}">
      <header class="side-page-header">
        ${action('close-side-page', 'Back', 'back', 'flat')}
        <h2>${sideTitle}</h2>
        <div class="side-page-tools">
          ${action('toggle-side-full', side.full ? 'Split view' : 'Expand full', 'monitor', 'flat')}
        </div>
      </header>
      <div class="side-page-body" id="side-page-body"></div>
    </section>` : '';

  app.innerHTML = `<div class="shell">${sidebar()}<div class="${stageClass}"${stageStyle}><main class="main" id="main-content" tabindex="-1">
      <header class="header"><span class="breadcrumb">${icon('folder', 'small')}<span>Workspaces</span><span class="crumb-sep" aria-hidden="true">/</span><strong>${escapeHtml(item.name)}</strong></span>
        <div class="header-tools"><span id="helper-status" class="connection${state.connected ? '' : ' offline'}" role="status">${helperStatus()}</span>${action('theme', '', 'moon', 'flat theme-button')}</div>
      </header>
      ${recoveryBanner()}
      <section class="hero"><div class="hero-top"><div class="hero-title"><h1>${escapeHtml(item.name)}</h1>
        ${item.description ? `<p>${escapeHtml(item.description)}</p>` : ''}</div>
        <div class="hero-actions">${demoMode ? '<a class="button large primary" href="setup.html">Set up on Windows</a>' : `${pending ? `<span class="connection">${count(pending, 'save')} in queue</span>` : ''}${action('settings', 'Smart saves', 'zap', 'large')}${action('save', 'Save snapshot', 'save', 'large primary')}`}</div></div>
        <div class="hero-summary">
          <div class="overview" aria-label="Workspace summary"><span>${icon('layers', 'small')}${count(resources(item).length, 'resource')}</span><span>${icon('clock', 'small')}${count(item.snapshots.length, 'snapshot')}</span><span class="auto-status${item.settings.auto ? ' enabled' : ''}">${icon(item.settings.auto ? 'status' : 'clock', 'small')}Auto-save ${item.settings.auto ? 'on' : 'off'}</span><span id="provider-badge"${item.settings.provider === 'rules' ? ' hidden' : ''}>${providerBadge(item)}</span></div>
          ${latest ? `<span class="last-saved">Last saved <time datetime="${latest.at}">${localDate(latest.at)}</time></span>` : ''}
        </div>
      </section>
      <nav class="tabs" aria-label="Workspace views">${tab('workspace', 'Working copy', 'layers')}${tab('timeline', 'Timeline', 'timeline')}${tab('compare', 'Time Machine', 'clock')}${tab('activity', 'Activity', 'pulse')}</nav>
      <div class="columns" data-view="${activeTab}">${activeTab === 'workspace' ? resourcePanel(item) : activeTab === 'compare' ? comparePanel(item) : activeTab === 'timeline' ? timelinePanel(item) : activityPanel(item)}
        <aside class="rail" aria-label="Snapshot controls">${snapshotsPanel(item)}${restorePanel(item)}</aside>
      </div>
      <footer class="local-note">${icon('lock', 'small')} <span>${demoMode ? 'Sample workspaces for the public demo.' : 'Workspace data is stored on this device.'}</span></footer>
    </main>${sideHtml}</div></div>`;
  refreshResourceFilter(item);
  refreshTimeline(item);
  enhanceSelects(app);
  syncThemeButton();
  if (side) {
    const body = app.querySelector('#side-page-body');
    if (side.kind === 'lab') {
      state.sideCleanup = mountRestoreLab(body, item);
    } else if (side.kind === 'vault') {
      mountVaultPanel(body, item);
    }
    bindSideResizer();
    requestAnimationFrame(() => app.querySelector('.workspace-stage')?.classList.add('side-ready'));
  }
}

function openDialog(title, body, footer = '') {
  dialog.innerHTML = `<form id="dialog-form"><div class="dialog-heading"><h2 id="dialog-title">${escapeHtml(title)}</h2>${iconAction('close', 'Close dialog', 'close')}</div>
    <div class="form-body">${body}<p class="form-error" role="alert" hidden></p></div><p class="dialog-feedback" role="alert" hidden></p>${footer ? `<div class="dialog-actions">${footer}</div>` : ''}</form>`;
  enhanceSelects(dialog);
  if (!dialog.open) {
    const active = document.activeElement;
    state.dialogTrigger = active instanceof HTMLButtonElement ? { ...active.dataset } : null;
    dialog.showModal();
  }
  return dialog.querySelector('form');
}

function formButtons(label) {
  return `<button type="submit" class="button primary">${escapeHtml(label)}</button>`;
}

function submitForm(form, handler) {
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('[type="submit"]');
    const errorBox = form.querySelector('.form-error');
    button.disabled = true;
    errorBox.hidden = true;
    try {
      await handler(Object.fromEntries(new FormData(form)));
      if (form === dialog.querySelector('form')) dialog.close();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      button.disabled = false;
    }
  });
}

function showNewProject() {
  const form = openDialog('New workspace', `
    <label class="field">Name<input name="name" required maxlength="60" placeholder="e.g. Algorithms lab" autofocus></label>
    <label class="field">Description <small>Optional</small><input name="description" maxlength="140"></label>`, (demoMode ? '' : action('import-ws', 'Import workspace', 'save', 'flat') + action('transfer-in', 'Import offline copies', 'folder', 'flat')) + formButtons('Create workspace'));
  form.querySelector('[data-action="import-ws"]')?.addEventListener('click', () => showImportWorkspace(workspace()));
  form.querySelector('[data-action="transfer-in"]')?.addEventListener('click', () => transferDialog(workspace()));
  submitForm(form, async fields => {
    const response = await api('new-project', fields);
    setState(response.state);
    setWorkspace(response.id);
    state.tab = 'workspace';
    render();
    toast('Workspace created.');
  });
}

function showResource(item, current, initialKind = 'tab') {
  const kind = current?.kind || initialKind;
  const form = openDialog(current ? 'Edit resource' : 'Add resource', `
    <label class="field">Type<select name="kind">${Object.entries(kinds).map(([key, value]) =>
      `<option value="${key}" ${key === kind ? 'selected' : ''}>${value.label}</option>`).join('')}</select></label>
    <label class="field">Name<input name="name" value="${escapeHtml(current?.name)}" maxlength="80" required autofocus></label>
    <label class="field"><span id="location-label">${kind === 'tab' ? 'URL' : kind === 'application' ? (state.mac ? 'Application path (.app)' : 'App path or Windows app ID') : 'Local path'}</span><input name="target" value="${escapeHtml(current?.target)}" placeholder="${escapeHtml(kinds[kind].placeholder)}" maxlength="4096" required></label>
    <div id="application-controls" ${kind === 'application' ? '' : 'hidden'}>${action('pick-application', 'Browse for an app', 'folder')}</div>
    <div class="document-controls" id="document-controls" hidden><div class="button-group">${action('choose-document', 'Browse files', 'folder')}${action('check-viewer', 'Find open viewer', 'monitor')}</div>
      <label class="field">Open with<select name="viewer"><option value="">System default app</option>${current?.viewer ? `<option value="${escapeHtml(current.viewer)}" selected>${escapeHtml(current.viewer.split(/[\\/]/).pop())}</option>` : ''}</select></label>
      <label class="check-field" ${state.mac ? 'hidden' : ''}><input type="checkbox" name="prefer_existing" ${current?.prefer_existing ? 'checked' : ''}> Use matching open window when available</label><div id="viewer-match" role="status"></div></div>
    <label class="field">Restore priority<input name="priority" type="number" min="0" max="100" step="1" value="${current?.priority ?? kinds[kind].priority}" required><small>Higher numbers open first. Use any whole number from 0 to 100.</small></label>
    <label class="check-field"><input type="checkbox" name="priority_locked" ${current?.priority_locked ? 'checked' : ''}> Lock this priority during smart saves and live scoring</label>`,
  `${current ? action('remove', 'Remove', '', 'danger', `data-id="${current.id}"`) : ''}${formButtons(current ? 'Save changes' : 'Add resource')}`);
  form.elements.kind.addEventListener('change', () => {
    const type = form.elements.kind.value;
    form.querySelector('#location-label').textContent = type === 'tab' ? 'URL' : type === 'application' ? (state.mac ? 'Application path (.app)' : 'App path or Windows app ID') : 'Local path';
    form.elements.target.placeholder = kinds[type].placeholder;
    if (!current) form.elements.priority.value = kinds[type].priority;
    form.querySelector('#application-controls').hidden = type !== 'application';
    form.querySelector('#document-controls').hidden = !['pdf', 'document'].includes(type);
  });
  form.querySelector('#document-controls').hidden = !['pdf', 'document'].includes(kind);
  submitForm(form, async fields => {
    const payload = { ...fields, workspace: item.id, id: current?.id, priority: Number(fields.priority), priority_locked: fields.priority_locked === 'on', prefer_existing: fields.prefer_existing === 'on' };
    setState(await api(current ? 'edit' : 'add', payload));
    render();
    toast(current ? 'Resource updated.' : 'Resource added.');
  });
}

function showSave(item) {
  const form = openDialog('Save snapshot', `<p>Save the current workspace with ${count(resources(item).length, 'resource')}.</p>
    <label class="field">Snapshot name<input name="name" autocomplete="off" required maxlength="80" placeholder="e.g. Ready for the demo" autofocus></label>
    <label class="check-field"><input type="checkbox" name="smart" ${item.settings.track || item.settings.provider !== 'rules' ? 'checked' : ''}> <span><strong>Rank restore order using recent activity</strong><small>${item.settings.provider === 'nvidia' ? `NVIDIA · ${item.provider?.state === 'connected' ? 'Connected' : 'Connection unverified'}` : item.settings.provider === 'ollama' ? 'Local Ollama' : 'Activity rules'}. Saved priorities appear in the snapshot inspector.</small></span></label>${archiveChoices(item)}`, formButtons('Save snapshot'));
  form.elements['offline-page']?.addEventListener('change', event => {
    const target = resources(item).find(r => r.id === event.target.value)?.target || '';
    form.querySelector('#capture-target').textContent = target.startsWith(location.origin + '/demo/')
      ? 'Built-in demo page · Available locally' : target;
  });
  submitForm(form, async fields => {
    const archive = new FormData(form).getAll('offline-file');
    if (fields.folder) archive.push(fields.folder);
    if (fields['offline-page']) archive.push(fields['offline-page']);
    const job = await api('save', { name: fields.name, smart: fields.smart === 'on', workspace: item.id, archive, layout: fields.layout === 'on' });
    state.jobs.set(item.id, (state.jobs.get(item.id) || 0) + 1);
    render();
    watchSave(item, job.id);
  });
}

function showImport(item) {
  const form = openDialog('Import browser tabs', `
    <label class="field">Tabs<textarea name="tabs" rows="6" required maxlength="60000" autofocus placeholder="https://example.com"></textarea>
      <small>Paste URLs one per line. For automatic capture, open Import tabs from the working copy.</small></label>`, formButtons('Import tabs'));
  submitForm(form, async fields => {
    const input = fields.tabs.trim();
    let tabs;
    if (input.startsWith('[')) {
      try {
        tabs = JSON.parse(input);
      } catch {
        throw new Error('Copy the tab list again or enter one URL per line.');
      }
    } else {
      tabs = input.split(/\r?\n/).map(url => url.trim()).filter(Boolean).map(url => ({ url }));
    }
    const oldCount = resources(state.projects.find(project => item.id === project.id)).length;
    setState(await api('import-tabs', { workspace: item.id, tabs }));
    const added = resources(state.projects.find(project => item.id === project.id)).length - oldCount;
    render();
    toast(added ? `${count(added, 'tab')} imported.` : 'These tabs are already in the workspace.');
  });
}

function statusText(info) {
  if (!info) return 'Checking the helper’s NVIDIA key…';
  if (info.state === 'connected') return `Connected · ${info.source} · checked ${localDate(info.checked)}`;
  if (info.state === 'failed') return info.error || 'Connection failed.';
  if (info.nvidia_key_available) return `Key available · ${info.source}. Test the selected model to connect.`;
  if (state.mac) return 'Set CONTEXTOS_NVIDIA_API_KEY in Terminal and start the launcher from that session.';
  return 'Set CONTEXTOS_NVIDIA_API_KEY in PowerShell or enter a key below.';
}

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function watchSave(item, id) {
  try {
    let job;
    do {
      await delay(220);
      job = await api(`jobs/${id}`);
    } while (job.status === 'Queued');
    if (job.status !== 'Saved') throw new Error(job.message);
    setState(await api('state'));
    const updated = state.projects.find(project => project.id === item.id);
    const picks = selection(updated);
    if (!picks.lastSaved || picks.lastSaved < job.at) {
      picks.lastSaved = job.at;
      picks.selected = job.at;
      picks.after = job.at;
      picks.before = updated.snapshots[updated.snapshots.findIndex(saved => saved.at === job.at) + 1]?.at;
      picks.comparison = undefined;
    }
    const partial = job.requested && job.archived !== job.requested;
    toast(job.requested ? `Snapshot saved · ${job.archived}/${job.requested} offline. ${partial ? 'See Offline recovery for details.' : ''}` : 'Snapshot saved.', Boolean(partial));
  } catch (error) {
    toast(error.message, true);
  } finally {
    state.jobs.set(item.id, state.jobs.get(item.id) - 1);
    render();
    if (state.tab === 'compare') refreshComparison();
  }
}

function showStructures() {
  openDialog('Data structures in ContextOS', `<div class="lab-entry">${action('restore-lab', 'Restore lab', 'heap')}<span>Walk through the live tree, hash table, stacks, FIFO queue, AVL path and max heap.</span></div>
    <dl class="structure-details">
    <dt>General tree</dt><dd>Groups each workspace into Code, Browser, Documents, and Apps.</dd>
    <dt>AVL tree</dt><dd>Indexes snapshots by timestamp. Time Machine reports how many nodes each lookup visited.</dd>
    <dt>Max heap</dt><dd>Pops the highest-priority resource first during a restore. Equal priorities follow their saved order.</dd>
    <dt>Hash table</dt><dd>Detects duplicate resources. The local vault uses SHA-256 keys to share identical file copies between snapshots.</dd>
    <dt>LRU cache</dt><dd>A doubly linked list and hash table keep unpinned screenshots in access order. The oldest unused preview leaves first when space runs out.</dd>
    <dt>Two stacks</dt><dd>Undo and redo traverse working-copy edits separately from saved versions.</dd>
    <dt>FIFO queue</dt><dd>Saves manual and automatic snapshot requests in the order received.</dd>
    <dt>Smart priorities</dt><dd>Suggests scores before saving. The binary max heap still decides what to open first.</dd>
  </dl>`);
}

function showSettings(item) {
  const prefs = item.settings;
  const providers = [['rules', 'Activity rules'], ['ollama', 'Local Ollama'], ['nvidia', 'NVIDIA API']];
  const backupChoices = demoMode ? [] : archiveFiles(resources(item));
  const folderChoices = demoMode ? [] : resources(item).filter(r => ['editor', 'explorer'].includes(r.kind));
  const form = openDialog('Smart saves', `
    <label class="check-field"><input type="checkbox" name="track" ${prefs.track ? 'checked' : ''}> <span><strong>Track focused time for saved resources</strong><small>Records focus sessions on this PC. It skips private tabs and ignores typing and page contents.</small></span></label>
    <label class="check-field"><input type="checkbox" name="auto" ${prefs.auto ? 'checked' : ''}> <span><strong>Save snapshots automatically</strong><small>Save after workspace edits, file changes, folder changes or tracked activity. Webpage copies require a manual save.</small></span></label>
    ${(backupChoices.length || folderChoices.length) ? `<section class="vault-choice" id="auto-files" ${prefs.auto ? '' : 'hidden'}>
      <h3>${icon('lock', 'small')} Back up files &amp; folder offline <small>Optional</small></h3>
      <p>Choose up to 20 files (64 MiB each) and optionally one project folder. Copies stay on this device. Keep the helper running to detect changes.</p>
      ${backupChoices.length ? `<div class="vault-files">${backupChoices.map(row => `<label class="check-field">
        <input type="checkbox" name="backup" value="${row.id}" ${prefs.backup_files?.[row.id] === row.target ? 'checked' : ''}>
        <span><strong>${escapeHtml(row.name)}</strong><small>${escapeHtml(row.target)}</small></span></label>`).join('')}</div>` : ''}
      ${folderChoices.length ? `<label class="field">Watch project folder<select name="backup_folder"><option value="">None</option>${folderChoices.map(row =>
        `<option value="${row.id}" ${prefs.backup_folders?.[row.id] === row.target ? 'selected' : ''}>${escapeHtml(row.name)}</option>`).join('')}</select>
        <small>Metadata-only change detection (skips .git, node_modules, .venv, links and secrets).</small></label>` : ''}
    </section>` : ''}
    <label class="field">Auto-save threshold in minutes<input type="number" name="minutes" min="1" max="120" required value="${prefs.minutes}"></label>
    <label class="check-field"><input type="checkbox" name="live" ${prefs.live ? 'checked' : ''}> <span><strong>Refresh suggested priorities in the background</strong><small>Checks about every 90 seconds while ContextOS is running.</small></span></label>
    <label class="field">Priority provider<select name="provider">${providers.map(([value, label]) => `<option value="${value}" ${prefs.provider === value ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
    <label class="field" id="provider-model">Model ID<input name="model" maxlength="100" value="${escapeHtml(prefs.model)}"><small id="model-hint"></small></label>
    <div class="pairing-area" id="nvidia-setup" hidden>
      <p id="nvidia-key-status" role="status">Checking the helper’s NVIDIA key…</p>
      <div class="button-group">${action('test-nvidia', 'Test NVIDIA connection', 'spark', '', 'disabled')}${action('toggle-nvidia-key', 'Connect or replace key', 'lock')}</div>
      <div id="nvidia-replacement" class="document-controls" hidden><label class="field">New NVIDIA API key<input id="new-nvidia-key" type="password" maxlength="512" autocomplete="off" spellcheck="false"><small>Your key is checked with NVIDIA, then encrypted for this Windows account.</small></label>${action('replace-nvidia', 'Verify and save key', 'check')}</div>
      <button type="button" class="button flat" data-action="forget-nvidia" hidden>Remove saved key</button>
      <p id="nvidia-test-result" role="status" hidden></p>
    </div>
    <div class="pairing-area">${action('get-pairing', 'Get capture pairing key', 'frame')}<p>Use this local pairing key with the ContextOS browser or VS Code extension.</p><input aria-label="Capture pairing key" id="pairing-key" readonly hidden></div>`, formButtons('Save settings'));
  const { provider, model, auto } = form.elements;
  const filePanel = form.querySelector('#auto-files');
  if (filePanel) auto.addEventListener('change', () => { filePanel.hidden = !auto.checked; });
  const models = { [prefs.provider]: prefs.model };
  let previous = prefs.provider;
  let status;
  function syncProvider() {
    const nvidia = provider.value === 'nvidia';
    form.querySelector('#provider-model').hidden = provider.value === 'rules';
    form.querySelector('#nvidia-setup').hidden = !nvidia;
    model.required = provider.value === 'ollama';
    model.placeholder = nvidia ? status?.nvidia_default_model || 'NVIDIA model ID' : 'Enter an installed model name';
    form.querySelector('#model-hint').textContent = nvidia
      ? 'Leave blank to use the default model. NVIDIA receives resource types, assigned priorities and numeric focus totals.'
      : 'Ollama runs on this PC. The model receives resource types, assigned priorities and numeric focus totals.';
    form.querySelector('[data-action="test-nvidia"]').disabled = !nvidia || !status?.nvidia_key_available;
    form.querySelector('[data-action="forget-nvidia"]').hidden = state.mac || status?.source !== 'Windows-protected';
    form.querySelector('[data-action="toggle-nvidia-key"]').hidden = state.mac;
    form.querySelector('[data-action="toggle-nvidia-key"]').lastChild.textContent = status?.nvidia_key_available ? 'Replace API key' : 'Connect API key';
  }
  provider.addEventListener('change', () => {
    models[previous] = model.value;
    previous = provider.value;
    model.value = models[previous] ?? '';
    form.querySelector('#nvidia-test-result').hidden = true;
    syncProvider();
  });
  form.addEventListener('provider-verified', event => {
    status = event.detail;
    form.querySelector('#nvidia-key-status').textContent = statusText(status);
    syncProvider();
  });
  syncProvider();
  api('provider-status', { workspace: item.id }).then(result => {
    if (!form.isConnected) return;
    status = result;
    form.querySelector('#nvidia-key-status').textContent = statusText(status);
    syncProvider();
  }).catch(error => {
    if (form.isConnected) form.querySelector('#nvidia-key-status').textContent = error.message;
  });
  submitForm(form, async fields => {
    const selected = new Set(new FormData(form).getAll('backup'));
    const backup_files = Object.fromEntries(backupChoices.filter(r => auto.checked && selected.has(r.id))
      .map(r => [r.id, r.target]));
    const pickedFolder = folderChoices.find(r => auto.checked && r.id === fields.backup_folder);
    const backup_folders = pickedFolder ? { [pickedFolder.id]: pickedFolder.target } : {};
    setState(await api('settings', { workspace: item.id, backup_files, backup_folders, track: fields.track === 'on', auto: fields.auto === 'on', live: fields.live === 'on',
      minutes: Number(fields.minutes), model: fields.model.trim(), provider: fields.provider }));
    render();
    refreshActivity();
    toast('Settings saved for this workspace.');
  });
}

function formatDuration(seconds) {
  const minutes = Math.floor(seconds / 60);
  return minutes ? `${minutes}m ${seconds % 60}s` : `${seconds}s`;
}

function activityContent(item) {
  const data = state.activity.get(item.id);
  if (!data) return '<p class="empty">Loading activity…</p>';
  if (data.error) return `<p class="empty">${escapeHtml(data.error)}</p>`;
  const selected = state.activityPicks.get(item.id) || '';
  const resource = data.resources.find(row => row.id === selected);
  const singleStats = resource && data.resource_stats?.[selected];
  const totals = selected ? singleStats ? [{ ...resource, ...singleStats }] : [] : data.totals;
  const visits = data.visits.filter(row => !selected || row.resource === selected).slice(0, selected ? 160 : 25);
  const peak = Math.max(1, ...totals.map(row => row.seconds));
  return `<div class="activity-summary"><span class="status-chip${item.settings.track ? ' active' : ''}">${item.settings.track ? 'Focus tracking on' : 'Focus tracking off'}</span>
      <span>${data.browser_seen ? `Browser signal ${escapeHtml(localDate(data.browser_seen))}` : 'Browser extension has not connected'}</span></div>
    <div class="activity-section"><h3>${resource ? escapeHtml(resource.name) : 'Focused time in the last 24 hours'}</h3>
      ${resource?.target ? `<p class="resource-location">${escapeHtml(resource.target)}</p>` : ''}
      ${totals.length ? totals.map(row => `<div class="activity-row"><div class="activity-ident">${typeIcon(row.kind)}<span><strong>${escapeHtml(row.name)}</strong><small title="${escapeHtml(row.target)}">${escapeHtml(row.target)}</small></span></div>
      <meter value="${row.seconds}" min="0" max="${peak}" aria-label="${escapeHtml(row.name)} focus duration">${row.seconds}</meter><span>${formatDuration(row.seconds)}<small>${count(row.visits, 'session')}</small></span></div>`).join('') : '<p>No focus time recorded. Enable tracking and switch to a saved window or tab to see activity here.</p>'}
    </div><div class="activity-section"><h3>Recent focus sessions</h3>
        ${visits.length ? `<ol class="activity-log">${visits.map(visit => `<li><span><strong>${escapeHtml(visit.name)}</strong><small>${escapeHtml(visit.source)} · <time datetime="${visit.start}" title="${visit.start}">${escapeHtml(sessionClock.format(new Date(visit.start)))}</time> → <time datetime="${visit.last}" title="${visit.last}">${escapeHtml(sessionClock.format(new Date(visit.last)))}</time></small></span><span>${escapeHtml(localDate(visit.start))}<small>${formatDuration(visit.seconds)}</small></span></li>`).join('')}</ol>` : '<p>Sessions appear here as you use the selected resources.</p>'}
    </div>`;
}

function activityPanel(item) {
  return `<section class="panel activity" aria-labelledby="activity-title">
    <div class="panel-heading"><div><h2 id="activity-title">Workspace activity</h2><p>Focus sessions for this workspace’s saved resources.</p></div><div class="button-group">${action('activity-refresh', 'Refresh', '')}${action('settings', 'Settings', 'spark')}</div></div>
    <label class="field activity-filter">Resource<select id="activity-filter"><option value="">All resources</option></select></label>
    <div id="activity-content">${activityContent(item)}</div>
  </section>`;
}

async function refreshActivity() {
  if (state.tab !== 'activity') return;
  const item = workspace();
  let data;
  try {
    data = await api('activity', { workspace: item.id });
  } catch (error) {
    data = { error: error.message };
  }
  if (state.tab === 'activity' && state.workspaceId === item.id) {
    const current = document.querySelector('#activity-content');
    state.activity.set(item.id, data);
    const picker = document.querySelector('#activity-filter');
    if (picker && data.resources) {
      const options = '<option value="">All resources</option>' + data.resources.map(row => `<option value="${row.id}">${escapeHtml(row.name)} · ${kinds[row.kind].label}</option>`).join('');
      if (picker.innerHTML !== options) picker.innerHTML = options;
      picker.value = state.activityPicks.get(item.id) || '';
      syncThemedSelect(picker);
    }
    const markup = activityContent(item);
    if (current && current.innerHTML !== markup) current.innerHTML = markup;
  }
}

async function showCapturePicker(item, mode) {
  if (demoMode) {
    openDialog(mode === 'browser' ? 'Import tabs on your laptop' : 'Open windows on your laptop',
      '<p>Install and start the ContextOS helper on your Windows laptop. Then use the same button in the local dashboard to scan your apps or paired tabs.</p><a class="button primary" href="setup.html">Windows setup</a>');
    return;
  }
  const browser = mode === 'browser';
  const input = { workspace: item.id };
  const title = browser ? 'Import open browser tabs' : 'Open apps and tabs';
  const sources = browser ? [{ route: 'capture-tabs', label: 'Paired browsers', empty: 'Pair a browser profile and enable tab sharing.' }]
    : [
      { route: 'windows', label: state.mac ? 'Mac apps' : 'Windows apps', empty: 'Open an app on this desktop or browse for an app.' },
      { route: 'capture-editor', label: 'VS Code', empty: 'Pair the VS Code extension and open a local file.' },
      { route: 'capture-explorer', label: state.mac ? 'Finder' : 'File Explorer', empty: 'Open a local folder or choose one manually.' },
    ];
  const note = browser ? 'Choose tabs shared by paired profiles. Private windows, queries, fragments and common sensitive routes are excluded.'
    : 'Choose apps, individual files from paired VS Code windows, or local folders. For browser tabs, use Import tabs.';
  const browse = browser ? action('manual-import', 'Enter URLs manually', '', 'flat')
    : action('manual-app', 'Browse for an app', 'monitor') + action('pick-folder', 'Choose folder', 'folder');
  const status = sources.map(source => `<li data-scan="${source.route}">
    <div><strong>${source.label}</strong><span role="status">Scanning…</span>
      ${iconAction('scan-source', 'Refresh ' + source.label, 'refresh', 'data-route="' + source.route + '"')}</div>
    <p hidden></p></li>`).join('');
  dialog.dataset.mode = 'capture';
  const form = openDialog(title, `<p>${note}</p><div class="button-group">${browse}</div>
    <ul class="capture-status" aria-label="Capture status">${status}</ul>
    <div class="capture-selection"><strong role="status">0 selected</strong>
      ${action('select-captured', 'Select all shown', '', 'flat')}${action('clear-captured', 'Clear', '', 'flat')}</div>
    <div class="capture-results">${sources.map(s => `<div data-results="${s.route}"></div>`).join('')}<div data-results="manual"></div></div>`,
    formButtons('Add selected resources'));
  const active = () => dialog.open && form.isConnected && state.workspaceId === item.id;
  const payloads = new WeakMap();
  const boxes = () => Array.from(form.querySelectorAll('[data-capture-index]'));
  const selected = () => boxes().filter(box => box.checked).map(box => payloads.get(box));
  const key = entry => entry.kind + ':' + (entry.kind === 'tab' ? entry.target : entry.target.toLowerCase());
  const updateCount = () => {
    const total = selected().length;
    form.querySelector('.capture-selection strong').textContent = total + ' selected';
    form.querySelector('[type="submit"]').disabled = !total || total > 1000;
    form.querySelector('[data-action="select-captured"]').disabled = !boxes().length;
    form.querySelector('[data-action="clear-captured"]').disabled = !total;
  };
  const renderGroups = (route, groups, defaults = new Set()) => {
    const target = form.querySelector(`[data-results="${route}"]`);
    const entries = [];
    const section = groups.filter(group => group.items.length).map(group => {
      const nested = new Map();
      for (const entry of group.items) {
        if (!nested.has(entry.group)) nested.set(entry.group, []);
        nested.get(entry.group).push(entry);
      }
      return `<details class="capture-group" open><summary>${escapeHtml(group.label)} <span>${count(group.items.length, 'resource')}</span></summary>${Array.from(nested, ([number, rows]) => {
        const label = browser ? 'Browser window ' + number : rows[0].kind === 'editor-file' ? 'Editor group ' + number : (state.mac ? 'Finder window ' : 'Explorer window ') + number;
        const list = rows.map(entry => {
          const index = entries.push({ kind: entry.kind, target: entry.target, name: entry.name.slice(0, 80), priority: kinds[entry.kind].priority }) - 1;
          const hint = entry.suggested ? `<small>Suggested from ${count(entry.count, 'window title')}. Reopens the app only.</small>` : '';
          const location = isPackagedApp(entry) ? 'Windows Start menu' : entry.target;
          return `<label class="capture-item"><input type="checkbox" data-capture-index="${index}" ${defaults.has(key(entry)) ? 'checked' : ''}><span><strong>${escapeHtml(entry.name)}</strong>${hint}<small title="${escapeHtml(entry.target)}">${escapeHtml(location)}</small></span></label>`;
        }).join('');
        return rows[0].kind === 'application' || route === 'manual' ? list : `<details open><summary>${escapeHtml(label)}</summary>${list}</details>`;
      }).join('')}</details>`;
    }).join('');
    target.innerHTML = section;
    target.querySelectorAll('[data-capture-index]').forEach(box => payloads.set(box, entries[Number(box.dataset.captureIndex)]));
    updateCount();
    return entries.length;
  };
  async function scan(source) {
    const row = form.querySelector(`[data-scan="${source.route}"]`);
    const refresh = row.querySelector('button');
    const badge = row.querySelector('[role="status"]');
    const detail = row.querySelector('p');
    const results = form.querySelector(`[data-results="${source.route}"]`);
    if (refresh.disabled) return;
    refresh.disabled = true;
    badge.innerHTML = '<span class="capture-spinner" aria-hidden="true"></span>Scanning…';
    row.className = 'capture-empty capture-scanning';
    detail.hidden = true;
    if (results && !results.childElementCount) {
      results.innerHTML = '<div class="capture-skeleton" aria-hidden="true"><span></span><span></span><span></span></div>';
    }
    try {
      const result = await api(source.route, input);
      if (!active()) return;
      const groups = capturedGroups(source.route, result);
      if (source.route === 'capture-explorer') {
        for (const group of groups) group.items = group.items.filter(entry => !folders.has(key(entry)));
      }
      const keep = new Set(selected().map(key));
      const total = renderGroups(source.route, groups, keep);
      row.className = total ? '' : 'capture-empty';
      badge.textContent = total ? count(total, 'resource') : 'Nothing found';
      detail.textContent = total ? '' : source.empty;
      detail.hidden = Boolean(total);
    } catch (error) {
      if (!active()) return;
      if (results?.querySelector('.capture-skeleton')) results.replaceChildren();
      const stale = results && results.childElementCount > 0;
      row.className = 'capture-error';
      badge.textContent = stale ? 'Previous results' : 'Scan failed';
      detail.textContent = error.message;
      detail.hidden = false;
    } finally {
      row.classList.remove('capture-scanning');
      refresh.disabled = false;
    }
  }
  const folders = new Map();
  form.addEventListener('change', updateCount);
  form.addEventListener('click', async event => {
    const button = event.target.closest('[data-action]');
    if (!button || !active()) return;
    const name = button.dataset.action;
    if (name === 'scan-source') return scan(sources.find(s => s.route === button.dataset.route));
    if (name === 'select-captured' || name === 'clear-captured') {
      boxes().forEach((box, i) => { box.checked = name === 'select-captured' && i < 1000; });
      updateCount();
    }
    if (name !== 'pick-folder') return;
    button.disabled = true;
    const errorBox = form.querySelector('.form-error');
    errorBox.hidden = true;
    try {
      const folder = await api('pick-folder', input);
      if (!active() || !folder.selected) return;
      const entry = { ...folder, kind: 'explorer', group: 1 };
      const existing = boxes().find(box => key(payloads.get(box)) === key(entry));
      if (existing) {
        existing.checked = true;
        updateCount();
      } else {
        folders.set(key(entry), entry);
        const keep = new Set(selected().map(key));
        keep.add(key(entry));
        renderGroups('manual', [{ label: 'Chosen folders', items: [...folders.values()] }], keep);
      }
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally {
      button.disabled = false;
    }
  });
  updateCount();
  sources.forEach(scan);
  submitForm(form, async () => {
    const rows = selected();
    if (!active() || !rows.length || rows.length > 1000) throw new Error('Select between 1 and 1,000 resources.');
    const previous = resources(workspace()).length;
    const response = await api('import-resources', { ...input, resources: rows });
    if (!active()) return;
    setState(response);
    render();
    const added = resources(workspace()).length - previous;
    toast(added ? `${count(added, 'resource')} added.` : 'The selected resources are already in the workspace.');
  });
}

function capturedGroups(route, result) {
  if (route === 'capture-tabs') return result.groups;
  if (route === 'capture-editor') return result.groups.map(group => ({ ...group, label: `VS Code · ${group.label}` }));
  if (route === 'windows') return [{ label: state.mac ? 'Mac apps' : 'Windows apps', items: result.windows.map(entry => ({
    kind: 'application', group: 1, name: entry.app.slice(0, 80), target: entry.path,
    suggested: entry.suggested, count: Number(entry.count) || 1,
  })) }];
  const windows = new Map();
  const items = result.folders.map((entry, index) => {
    const key = entry.window || `folder-${index}`;
    if (!windows.has(key)) windows.set(key, windows.size + 1);
    return { kind: 'explorer', group: windows.get(key), name: entry.name || entry.path.split(/[\\/]/).pop() || entry.path, target: entry.path };
  });
  return [{ label: state.mac ? 'Finder' : 'File Explorer', items }];
}

async function inspectSnapshot(item, at) {
  const selected = at || selection(item).selected;
  const { snapshot, visits } = await api('snapshot', { workspace: item.id, at: selected });
  showPreview(item, snapshot.resources, selected, snapshot.resources[0]?.id, { snapshot, visits });
}

function showPreview(workspaceItem, list, at, resourceId, context) {
  const title = context ? context.snapshot.name : 'Resource preview';
  const snapshotInfo = context ? `<p>${escapeHtml(context.snapshot.source || 'Manual')} snapshot · ${escapeHtml(context.snapshot.ranking || 'Manual')} priorities · AVL lookup visited ${count(context.visits, 'node')}</p>` : '';
  if (!list.length) {
    openDialog(title, `${snapshotInfo}<p>This snapshot has no saved resources.</p>`);
    return;
  }
  state.preview = { workspace: workspaceItem.id, at, list, selected: resourceId };
  dialog.dataset.mode = 'preview';
  openDialog(title, `${snapshotInfo}<label class="field">Saved resource<select id="preview-choice" autofocus>${list.map(item =>
    `<option value="${item.id}" ${item.id === resourceId ? 'selected' : ''}>${escapeHtml(item.name)} · ${kinds[item.kind].label}</option>`).join('')}</select></label>
    <div id="preview-content"></div>`, action('open-resource', 'Open resource', 'outside', 'primary'));
  renderPreview();
}

function renderPreview() {
  const preview = state.preview;
  const item = preview.list.find(resource => resource.id === preview.selected);
  const isWeb = item.kind === 'tab';
  const tabTarget = isWeb && /^https?:\/\//i.test(item.target) ? new URL(item.target) : null;
  const demo = tabTarget && tabTarget.origin === location.origin && tabTarget.pathname.startsWith('/demo/');
  if (demo) tabTarget.searchParams.set('theme', document.documentElement.dataset.theme);
  const docTarget = item.kind !== 'pdf' ? '' : demoMode ? 'vigilant-brief.pdf' :
    '/api/pdf-preview?' + new URLSearchParams({ workspace: preview.workspace, at: preview.at, id: item.id });
  let content = '';
  if (tabTarget) {
    content = `<iframe src="${escapeHtml(tabTarget)}" title="Preview of ${escapeHtml(item.name)}" sandbox="${demo ? 'allow-same-origin' : 'allow-scripts'}" referrerpolicy="no-referrer"></iframe>${demo ? '' : '<p class="preview-hint">If the page blocks previews, use <strong>Open resource</strong> to open it in your browser.</p>'}`;
  } else if (docTarget) {
    content = `<iframe src="${escapeHtml(docTarget)}" title="Preview of ${escapeHtml(item.name)}"></iframe>`;
  } else if (item.kind === 'document' && item.target.toLowerCase().endsWith('.docx')) {
    content = '<div class="word-preview" id="word-preview" role="status">Loading document text…</div>';
    const query = new URLSearchParams({ workspace: preview.workspace, at: preview.at, id: item.id });
    api(`word-preview?${query}`).then(result => {
      const target = document.querySelector('#word-preview');
      if (target && state.preview === preview && state.preview.selected === item.id) target.textContent = result.text || 'No readable text was found.';
    }).catch(error => {
      const target = document.querySelector('#word-preview');
      if (target && state.preview === preview && state.preview.selected === item.id) target.textContent = error.message;
    });
  } else {
    content = `<div class="app-preview">${typeIcon(item.kind)}<strong>${escapeHtml(item.name)}</strong><span>${kinds[item.kind].label}</span><p>${demoMode ? 'Sample desktop resource' : 'Open this resource to view it in its desktop app.'}</p></div>`;
  }
  const explanation = item.priority_locked ? 'Priority locked at ' + item.priority
    : item.signals ? `Base ${item.base_priority} → ${item.priority} · ${item.signals.seconds}s in focus · ${count(item.signals.visits, 'visit')} in the last 24 hours at save time` : '';
  document.querySelector('#preview-content').innerHTML = `${explanation ? `<p class="lookup-note">${escapeHtml(explanation)}</p>` : ''}<div class="preview-target"><span>${escapeHtml(item.target)}${item.viewer ? `<small>Opens with ${escapeHtml(item.viewer.split(/[\\/]/).pop())}</small>` : ''}</span><span class="priority" aria-label="Priority ${item.priority}">${item.priority}</span></div>${content}`;
}

async function loadSnapshot(item) {
  const { selected } = selection(item);
  setState(await api('load', { workspace: item.id, at: selected }));
  state.tab = 'workspace';
  render();
  toast('Snapshot loaded into the working copy.');
}

function anyRestoreRunning() {
  return [...state.runs.values()].some(run => run.status === 'Running');
}

async function runRestore(item, preview) {
  if (anyRestoreRunning()) return;
  const at = selection(item).selected;
  const run = await api('restore', { workspace: item.id, at, preview });
  await followRestore(item, run, preview);
}

async function teleport(item, at) {
  if (anyRestoreRunning()) return;
  const result = await api('teleport', { workspace: item.id, at });
  setState(result.state);
  selection(workspace()).selected = result.at;
  await followRestore(workspace(), result.run, false);
}

async function followRestore(item, run, preview) {
  if (!preview && session) session.recovery = null;
  state.runs.set(item.id, run);
  render();
  const restorePanel = document.querySelector('#restore-title');
  if (restorePanel && restorePanel.getBoundingClientRect().bottom > window.innerHeight) {
    restorePanel.scrollIntoView({ block: 'center', behavior: 'instant' });
  }
  try {
    while (run.status === 'Running') {
      await delay(200);
      const previous = run;
      run = await api(`restores/${run.id}`);
      state.runs.set(item.id, run);
      if (state.workspaceId === item.id && (run.steps.length !== previous.steps.length ||
          run.status !== previous.status || run.stopping !== previous.stopping)) {
        const body = document.querySelector('#restore-body');
        const stop = body.querySelector('[data-action="stop-restore"]');
        if (stop && run.status === 'Running') {
          const next = document.createElement('div');
          next.innerHTML = restoreContent(item);
          for (const selector of ['.restore-status', '.progress', '.steps']) {
            const node = next.querySelector(selector);
            if (!node) continue;
            const old = body.querySelector(selector);
            if (old) old.replaceWith(node);
            else body.querySelector('.lookup-note').before(node);
          }
          stop.disabled = Boolean(run.stopping);
        } else body.innerHTML = restoreContent(item);
      }
    }
    const failed = run.steps.filter(step => step.outcome === 'Failed').length;
    if (run.error) {
      toast(run.error, true);
    } else if (run.status === 'Stopped') {
      toast('Stopped pending launches. Already opened apps stay open.');
    } else if (run.offline) {
      const total = outcome => run.steps.filter(step => step.outcome === outcome).length;
      toast(`${total('Recovered') + total('Saved only')} recovered · ${total('Launch requested')} launches · ${total('Skipped')} skipped · ${failed} failed`, Boolean(failed));
    } else toast(preview ? 'Restore preview complete.' : failed ? `Restore finished with ${count(failed, 'failed launch')}.` : 'Launch requests complete.', Boolean(failed));
  } catch (error) {
    state.runs.set(item.id, { ...run, status: 'Interrupted' });
    throw error;
  } finally {
    render();
  }
}

async function refreshComparison() {
  const item = workspace();
  if (state.tab !== 'compare' || item.snapshots.length < 2) return;
  const picks = selection(item);
  const { before, after } = picks;
  const isCurrent = () => state.tab === 'compare' && state.workspaceId === item.id && picks.before === before && picks.after === after;
  try {
    const result = await api('compare', { workspace: item.id, before, after });
    if (isCurrent()) {
      picks.comparison = result;
      document.querySelector('#compare-result').innerHTML = compareContent(picks);
    }
  } catch (error) {
    if (isCurrent()) document.querySelector('#compare-result').innerHTML = `<p class="empty">${escapeHtml(error.message)}</p>`;
  }
}

function applyPriorityStatus(item, response) {
  if (workspace() !== item) return;
  const changed = item.priorities?.at !== response.priorities?.at;
  item.priorities = response.priorities;
  item.provider = response.provider;
  if (state.workspaceId !== item.id) return;
  const badge = document.querySelector('#provider-badge');
  if (badge) badge.innerHTML = providerBadge(item);
  const summary = document.querySelector('#priority-summary');
  if (summary && (!response.queued || !summary.textContent.includes('Scoring'))) {
    const markup = response.queued ? 'Scoring priorities…' : prioritySummary(item);
    if (summary.innerHTML !== markup) summary.innerHTML = markup;
  }
  if (changed) {
    for (const resource of resources(item)) {
      const label = document.querySelector(`[data-resource-id="${resource.id}"] .row-priorities`);
      if (label) label.innerHTML = priorityLabel(resource, item);
    }
  }
}

async function refreshPriorities(item, button) {
  button.disabled = true;
  const summary = document.querySelector('#priority-summary');
  if (summary) summary.textContent = 'Scoring priorities…';
  try {
    await api('refresh-priorities', { workspace: item.id });
    for (let attempt = 0; attempt < 32; attempt += 1) {
      const result = await api('priority-status', { workspace: item.id });
      applyPriorityStatus(item, result);
      if (!result.queued) return;
      await delay(600);
    }
  } finally {
    button.disabled = false;
  }
}

async function chooseDocument(form, browsing, button) {
  button.disabled = true;
  const note = form.querySelector('#viewer-match');
  note.textContent = browsing ? 'Waiting for the file chooser…' : 'Checking open windows…';
  try {
    const reply = await api(browsing ? 'pick-document' : 'document-viewers', { workspace: state.workspaceId, target: form.elements.target.value });
    if (!form.isConnected) return;
    if (!reply.selected) { note.textContent = 'File selection canceled.'; return; }
    if (browsing) {
      form.elements.kind.value = reply.target.toLowerCase().endsWith('.pdf') ? 'pdf' : 'document';
      form.elements.kind.dispatchEvent(new Event('change'));
      form.elements.target.value = reply.target;
      if (!form.elements.name.value.trim()) form.elements.name.value = reply.name.slice(0, 80);
    }
    const previous = form.elements.viewer.value;
    form.elements.viewer.innerHTML = '<option value="">System default app</option>' + reply.viewers.map(viewer =>
      `<option value="${escapeHtml(viewer.path)}">${escapeHtml(viewer.name)}${viewer.open ? ' · possible open match' : ''}</option>`).join('');
    if (reply.viewers.some(viewer => viewer.path === previous)) form.elements.viewer.value = previous;
    syncThemedSelect(form.elements.viewer);
    const matches = reply.viewers.filter(viewer => viewer.open);
    note.innerHTML = matches.length ? `<p>Window titles suggest this file may be open.</p><div class="button-group">${matches.map(viewer => action('connect-viewer', `Use open ${viewer.name}`, 'check', '', `data-viewer="${escapeHtml(viewer.path)}"`)).join('')}</div>`
      : `<p>${escapeHtml(reply.viewer_warning || 'No matching open window was found. Choose an app above or keep the system default.')}</p>`;
  } catch (error) {
    note.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

app.addEventListener('click', async event => {
  const button = event.target.closest('button[data-action]');
  if (!button || button.disabled) return;
  const item = workspace();
  const { action: name, id, tab, at } = button.dataset;
  try {
    switch (name) {
      case 'workspace':
        setWorkspace(id);
        render();
        refreshComparison();
        refreshActivity();
        app.querySelector(`[data-id="${id}"].workspace-choice`)?.focus({ preventScroll: true });
        break;
      case 'tab':
        state.tab = tab;
        render();
        app.querySelector(`[data-tab="${tab}"]`).focus({ preventScroll: true });
        refreshComparison();
        refreshActivity();
        break;
      case 'review-session': await reviewSession(); break;
      case 'dismiss-session':
        await api('dismiss-session', { workspace: item.id, recovery: session.recovery });
        session.recovery = null;
        render();
        break;
      case 'new-project': showNewProject(); break;
      case 'setup-check': await showSetupCheck(item); break;
      case 'structures': showStructures(); break;
      case 'restore-lab': openSidePage('lab', true); break;
      case 'open-recovery': openSidePage('vault', false); break;
      case 'close-side-page': closeSidePage(); break;
      case 'toggle-side-full':
        if (state.sidePage) {
          state.sidePage.full = !state.sidePage.full;
          render();
        }
        break;
      case 'theme': changeTheme(button); break;
      case 'vault':
        if (at) selection(item).selected = at;
        openSidePage('vault', false);
        break;
      case 'vault-folder': await api(name, {workspace: item.id}); break;
      case 'protection': showProtection(item); break;
      case 'settings': showSettings(item); break;
      case 'capture-windows': await showCapturePicker(item, 'windows'); break;
      case 'inspect-resource': showPreview(item, resources(item), '', id); break;
      case 'inspect-snapshot': await inspectSnapshot(item, at); break;
      case 'activity-refresh': await refreshActivity(); break;
      case 'resource-activity':
        state.activityPicks.set(item.id, id);
        state.tab = 'activity';
        render();
        focusThemedSelect(document.querySelector('#activity-filter'));
        await refreshActivity();
        break;
      case 'add': showResource(item); break;
      case 'import': await showCapturePicker(item, 'browser'); break;
      case 'edit': showResource(item, resources(item).find(resource => resource.id === id)); break;
      case 'save': showSave(item); break;
      case 'load': await loadSnapshot(item); break;
      case 'undo':
      case 'redo':
        setState(await api(name, { workspace: item.id }));
        render();
        toast(name === 'undo' ? 'Edit undone.' : 'Edit redone.');
        break;
      case 'pick':
        selection(item).selected = at;
        render();
        app.querySelector(`[data-at="${at}"]`).focus({ preventScroll: true });
        break;
      case 'locate': locateReplacement(item, id); break;
      case 'open-current':
        await api('open-resource', { workspace: item.id, id });
        toast('Opening the working copy.');
        break;
      case 'preview': await runRestore(item, true); break;
      case 'restore': await runRestore(item, false); break;
      case 'stop-restore':
      case 'retry-restore':
      case 'restore-available': {
        button.disabled = true;
        try {
          const result = await api(name, { workspace: item.id, run: button.dataset.run });
          if (name !== 'stop-restore') await followRestore(item, result, false);
        } finally {
          button.disabled = false;
        }
        break;
      }
      case 'teleport': await teleport(item, at); break;
      case 'more-snapshots': timelineState(item).limit += 30; refreshTimeline(item); break;
      case 'refresh-priorities': await refreshPriorities(item, button); break;
    }
  } catch (error) {
    if (error.latest && state.workspaceId === item.id && ['preview', 'restore', 'load', 'teleport'].includes(name)) {
      confirmLatest(item, error, name);
    } else toast(error.message, true);
  }
});

app.addEventListener('toggle', event => {
  const group = event.target;
  if (group.matches('.actions-menu') && !group.open) moveOptionHighlight(group.querySelector('.actions-menu-content'), null);
  if (!group.dataset.group || !group.isConnected) return;
  if ((state.queries.get(state.workspaceId) || '').trim()) return;
  const key = `${state.workspaceId}:${group.dataset.group}`;
  if (group.open) state.collapsed.delete(key);
  else state.collapsed.add(key);
}, true);

document.addEventListener('click', event => {
  const menu = app.querySelector('.actions-menu[open]');
  if (menu && !menu.contains(event.target) && !dialog.open) menu.open = false;
});

for (const type of ['pointerover', 'focusin']) {
  app.addEventListener(type, event => {
    const option = event.target.closest('.actions-menu-content .button:not(:disabled)');
    if (option && event.pointerType !== 'touch') moveOptionHighlight(option.parentElement, option);
  });
}

for (const type of ['pointerout', 'focusout']) {
  app.addEventListener(type, event => {
    const menu = event.target.closest('.actions-menu-content');
    if (menu && !menu.contains(event.relatedTarget)) moveOptionHighlight(menu, null);
  });
}

const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
document.addEventListener('click', event => {
  if (reducedMotion.matches) return;
  const selector = '.icon, .workspace-icon, .brand img, .select-arrow';
  const control = event.target.closest('button:not(:disabled), summary, a');
  const glyph = control?.querySelector(selector) || event.target.closest(selector);
  if (glyph) glyph.animate([
    { scale: '.77', offset: 0 },
    { scale: '1.28', offset: .56 },
    { scale: '1.13', offset: 1 },
  ], { duration: 295, easing: 'cubic-bezier(.2, .7, .3, 1)' });
}, true);

document.addEventListener('keydown', event => {
  if (dialog.open || event.defaultPrevented) return;
  if (event.key === 'Escape') {
    const menu = app.querySelector('.actions-menu[open]');
    if (menu) {
      menu.open = false;
      menu.querySelector('summary').focus();
    }
  }
  if (event.key.toLowerCase() !== 'k' || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
  const search = document.querySelector('#resource-search');
  if (search) {
    event.preventDefault();
    search.focus();
  }
});

app.addEventListener('input', event => {
  if (event.target.id === 'timeline-search') {
    timelineState(workspace()).query = event.target.value;
    timelineState(workspace()).limit = 30;
    refreshTimeline(workspace());
    return;
  }
  if (event.target.id !== 'resource-search') return;
  state.queries.set(state.workspaceId, event.target.value);
  refreshResourceFilter(workspace());
});

app.addEventListener('change', event => {
  if (event.target.id === 'workspace-picker') {
    const id = event.target.value;
    setWorkspace(id);
    render();
    focusThemedSelect(document.querySelector('#workspace-picker'));
    refreshComparison();
    refreshActivity();
    return;
  }
  if (event.target.id === 'activity-filter') {
    state.activityPicks.set(state.workspaceId, event.target.value);
    document.querySelector('#activity-content').innerHTML = activityContent(workspace());
    return;
  }
  const field = event.target.dataset.compare;
  if (field) {
    const item = workspace();
    const picks = selection(item);
    picks[field] = event.target.value;
    rememberView(item);
    picks.comparison = undefined;
    event.target.closest('.compare-pick').querySelector('small').textContent = compareSnapshotMeta(item, picks[field]);
    document.querySelector('#compare-result').innerHTML = compareContent(picks);
    refreshComparison();
  }
});

dialog.addEventListener('click', async event => {
  const button = event.target.closest('button[data-action]');
  if (button?.dataset.action === 'manual-app') {
    delete dialog.dataset.mode;
    showResource(workspace(), null, 'application');
    dialog.querySelector('[data-action="pick-application"]').focus();
  }
  if (button?.dataset.action === 'pick-application') {
    const form = button.form;
    button.disabled = true;
    try {
      const result = await api('pick-application', { workspace: state.workspaceId });
      if (form.isConnected && form.elements.kind.value === 'application' && result.selected) {
        form.elements.target.value = result.target;
        if (!form.elements.name.value.trim()) form.elements.name.value = result.name;
        form.elements.name.focus();
      }
    } catch (error) {
      if (form.isConnected) toast(error.message, true);
    } finally {
      button.disabled = false;
    }
  }
  if (button?.dataset.action === 'restore-lab') openSidePage('lab', true);
  if (button?.dataset.action === 'close') dialog.close();
  if (button?.dataset.action === 'manual-import') { delete dialog.dataset.mode; showImport(workspace()); }
  if (['choose-document', 'check-viewer'].includes(button?.dataset.action)) {
    await chooseDocument(dialog.querySelector('form'), button.dataset.action === 'choose-document', button);
  }
  if (button?.dataset.action === 'connect-viewer') {
    const { viewer, prefer_existing } = dialog.querySelector('form').elements;
    viewer.value = button.dataset.viewer;
    syncThemedSelect(viewer);
    prefer_existing.checked = true;
    dialog.querySelector('#viewer-match').textContent = 'Viewer selected. Save the resource to connect it.';
  }
  if (button?.dataset.action === 'open-resource' && state.preview) {
    const { workspace, at, selected } = state.preview;
    try {
      await api('open-resource', { workspace, at, id: selected });
      toast('Open requested.');
    } catch (error) {
      toast(error.message, true);
    }
  }
  if (button?.dataset.action === 'get-pairing') {
    try {
      const { key } = await api('pairing', { workspace: state.workspaceId });
      const field = dialog.querySelector('#pairing-key');
      if (field) { field.value = key; field.hidden = false; field.select(); field.focus(); }
    } catch (error) {
      toast(error.message, true);
    }
  }
  if (button?.dataset.action === 'forget-nvidia') {
    if (!window.confirm('Remove the saved Windows key for all workspaces? An environment key may still be available.')) return;
    button.disabled = true;
    try {
      const result = await api('forget-nvidia', { workspace: state.workspaceId, confirm: true });
      button.form.dispatchEvent(new CustomEvent('provider-verified', { detail: result.status }));
      button.form.querySelector('#new-nvidia-key').value = '';
      const note = button.form.querySelector('#nvidia-test-result');
      note.hidden = false;
      note.textContent = 'Saved key removed from this device. Revoke it at NVIDIA to invalidate it elsewhere.';
      setState(await api('state'));
      render();
    } catch (error) { toast(error.message, true); }
    finally { button.disabled = false; }
  }
  if (button?.dataset.action === 'toggle-nvidia-key') {
    const replacement = dialog.querySelector('#nvidia-replacement');
    replacement.hidden = !replacement.hidden;
    if (!replacement.hidden) replacement.querySelector('input').focus();
  }
  if (['test-nvidia', 'replace-nvidia'].includes(button?.dataset.action)) {
    const form = dialog.querySelector('form');
    const note = form.querySelector('#nvidia-test-result');
    const model = form.elements.model.value.trim();
    const replacing = button.dataset.action === 'replace-nvidia';
    const keyInput = form.querySelector('#new-nvidia-key');
    const key = replacing ? keyInput.value.trim() : undefined;
    if (replacing) keyInput.value = '';
    button.disabled = true;
    note.hidden = false;
    note.textContent = 'Testing with a sample priority score…';
    try {
      const result = await api(button.dataset.action, { workspace: state.workspaceId, model, key });
      note.textContent = `Connected to ${result.model}. Save settings to use it.`;
      form.dispatchEvent(new CustomEvent('provider-verified', { detail: result.status }));
      if (workspace().settings.provider === 'nvidia') {
        workspace().provider = result.status;
        document.querySelector('#provider-badge').innerHTML = providerBadge(workspace());
      }
    } catch (error) {
      note.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }
  if (button?.dataset.action === 'remove') {
    button.disabled = true;
    try {
      setState(await api('remove', { workspace: state.workspaceId, id: button.dataset.id }));
      dialog.close();
      render();
      toast('Resource removed. Use Undo to bring it back.');
    } catch (error) {
      const errorBox = dialog.querySelector('.form-error');
      errorBox.textContent = error.message;
      errorBox.hidden = false;
      button.disabled = false;
    }
  }
});

dialog.addEventListener('change', event => {
  if (event.target.id !== 'preview-choice' || !state.preview) return;
  state.preview.selected = event.target.value;
  renderPreview();
});

dialog.addEventListener('close', () => {
  if (dialog.open) return;
  const restoreFocus = document.activeElement === document.body || dialog.contains(document.activeElement);
  delete dialog.dataset.mode;
  dialog.replaceChildren();
  state.preview = null;
  const trigger = state.dialogTrigger;
  if (trigger && restoreFocus) Array.from(app.querySelectorAll('button[data-action]')).find(button =>
    Object.entries(trigger).every(([key, value]) => button.dataset[key] === value))?.focus({ preventScroll: true });
  state.dialogTrigger = null;
});

setInterval(() => refreshActivity(), 8000);
setInterval(async () => {
  const item = workspace();
  if (!item || (!item.settings.live && item.settings.provider !== 'nvidia')) return;
  try {
    applyPriorityStatus(item, await api('priority-status', { workspace: item.id }));
  } catch {
    // The helper indicator reflects the lost connection.
  }
}, 6000);
setInterval(async () => {
  if (dialog.open || document.activeElement?.id === 'resource-search' || !state.projects.some(item => item.settings.auto)) return;
  try {
    const payload = await api('state');
    if (dialog.open || document.activeElement?.id === 'resource-search') return;
    if (!payload.projects.some(item => state.projects.find(previous => previous.id === item.id)?.snapshots[0]?.at !== item.snapshots[0]?.at)) return;
    setState(payload);
    render();
    refreshComparison();
    refreshActivity();
  } catch {
    // The persistent helper status reflects a lost connection.
  }
}, 10000);

api('state').then(payload => {
  setState(payload);
  session = payload.session;
  if (session) {
    const pos = session.position;
    if (state.projects.some(project => project.id === pos.workspace)) {
      setWorkspace(pos.workspace);
      state.tab = ['workspace', 'timeline', 'activity', 'compare'].includes(pos.tab) ? pos.tab : 'workspace';
      state.picks.set(pos.workspace, { selected: pos.selected, before: pos.before, after: pos.after });
    }
    session.target = session.restore?.workspace || state.workspaceId;
  }
  render();
  if (state.tab === 'compare') refreshComparison();
  if (state.tab === 'activity') refreshActivity();
}).catch(error => {
  app.textContent = error.message;
  app.setAttribute('aria-busy', 'false');
});
