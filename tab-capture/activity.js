'use strict';

if (typeof importScripts === 'function') importScripts('privacy.js');
const ext = globalThis.browser ?? globalThis.chrome;
const endpoint = 'http://127.0.0.1:8765/api/browser-focus';
const alarm = 'contextos-focus';
let pending = Promise.resolve();
let syncTimer;

function browserName() {
  const agent = navigator.userAgent;
  return agent.includes('Firefox/') ? 'Firefox' : agent.includes('Edg/') ? 'Edge' : agent.includes('OPR/') ? 'Opera' : 'Chromium browser';
}

async function activeUrl() {
  if (await ext.idle.queryState(60) !== 'active') return '';
  const window = await ext.windows.getLastFocused();
  if (!window?.focused || window.incognito) return '';
  const [tab] = await ext.tabs.query({ windowId: window.id, active: true });
  return tab && !tab.incognito ? safeTabUrl(tab.url) : '';
}

async function tabsInWindows() {
  const windows = await ext.windows.getAll({ populate: true, windowTypes: ['normal'] });
  return windows.filter(window => !window.incognito).flatMap((window, index) =>
    (window.tabs || []).filter(tab => !tab.incognito).map(tab => ({ target: safeTabUrl(tab.url), group: index + 1 }))
  ).filter(tab => tab.target).slice(0, 500);
}

async function send(key, body) {
  const response = await fetch(endpoint, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-ContextOS-Key': key },
    body: JSON.stringify(body), signal: AbortSignal.timeout(3000), redirect: 'error',
  });
  return response.ok;
}

function sync() {
  pending = pending.then(async () => {
    const saved = await ext.storage.local.get(['pairingKey', 'client', 'label', 'shareTabs']);
    if (!saved.pairingKey) return false;
    const client = saved.client || crypto.randomUUID();
    if (!saved.client) await ext.storage.local.set({ client });
    return send(saved.pairingKey, { url: await activeUrl(), client, label: saved.label || browserName(),
      tabs: saved.shareTabs ? await tabsInWindows() : [] });
  }).catch(() => false);
  return pending;
}

function scheduleSync() {
  clearTimeout(syncTimer);
  syncTimer = setTimeout(sync, 180);
}

async function maintainAlarm() {
  const { pairingKey } = await ext.storage.local.get('pairingKey');
  if (pairingKey && !await ext.alarms.get(alarm)) await ext.alarms.create(alarm, { periodInMinutes: 0.5 });
}

async function configure(message) {
  const { pairingKey, client } = await ext.storage.local.get(['pairingKey', 'client']);
  if (message.action === 'sync') return { ok: await sync() };
  if (message.action === 'disconnect') {
    await ext.storage.local.remove(['pairingKey', 'shareTabs']);
    await ext.alarms.clear(alarm);
    await pending;
    if (pairingKey) await send(pairingKey, { url: '', client, disconnect: true }).catch(() => false);
    return { ok: true };
  }
  if (!await send(message.key, { url: '' })) return { ok: false };
  await ext.storage.local.set({ pairingKey: message.key, client: client || crypto.randomUUID() });
  await maintainAlarm();
  sync();
  return { ok: true };
}

ext.runtime.onMessage.addListener((message, sender, respond) => {
  if (sender.id !== ext.runtime.id || !['pair', 'disconnect', 'sync'].includes(message.action)) return false;
  configure(message).then(respond).catch(() => respond({ ok: false }));
  return true;
});
ext.runtime.onStartup.addListener(() => { maintainAlarm().catch(() => {}); sync(); });
ext.tabs.onActivated.addListener(scheduleSync);
ext.tabs.onRemoved.addListener(scheduleSync);
ext.tabs.onUpdated.addListener((_id, change) => { if (change.url) scheduleSync(); });
ext.windows.onFocusChanged.addListener(scheduleSync);
ext.alarms.onAlarm.addListener(event => { if (event.name === alarm) sync(); });
ext.idle.setDetectionInterval(60);
ext.idle.onStateChanged.addListener(sync);
