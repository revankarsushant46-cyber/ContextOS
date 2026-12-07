'use strict';

const ext = globalThis.browser ?? globalThis.chrome;
const pairing = document.querySelector('#pair');
const disconnect = document.querySelector('#disconnect');
const controls = document.querySelector('#capture-controls');
const connection = document.querySelector('#connection');
const label = document.querySelector('#browser-label');
const share = document.querySelector('#share-tabs');
const localOrigin = 'http://127.0.0.1/*';

function showPairing(active, message = '') {
  pairing.hidden = active;
  disconnect.hidden = !active;
  controls.hidden = !active;
  connection.textContent = message;
}

ext.storage.local.get(['pairingKey', 'label', 'shareTabs']).then(saved => {
  label.value = saved.label || '';
  share.checked = Boolean(saved.shareTabs);
  showPairing(Boolean(saved.pairingKey), saved.pairingKey ? 'Paired with this computer.' : 'Get a pairing key from Smart saves.');
});

pairing.addEventListener('submit', async event => {
  event.preventDefault();
  const key = document.querySelector('#pairing').value.trim();
  try {
    if (!await ext.permissions.request({ origins: [localOrigin] })) return;
    const result = await ext.runtime.sendMessage({ action: 'pair', key });
    showPairing(result.ok, result.ok ? 'Paired with this computer.' : 'Start ContextOS and check the pairing key.');
  } catch {
    showPairing(false, 'Could not reach the local helper.');
  }
});

disconnect.addEventListener('click', async () => {
  await ext.runtime.sendMessage({ action: 'disconnect' });
  await ext.permissions.remove({ origins: [localOrigin] });
  showPairing(false, 'Disconnected.');
});

async function sync() {
  try {
    await ext.storage.local.set({ label: label.value.trim(), shareTabs: share.checked });
    const result = await ext.runtime.sendMessage({ action: 'sync' });
    connection.textContent = result.ok ? (share.checked ? 'Tab list sent to ContextOS.' : 'The tab list is turned off.') : 'The helper is unavailable.';
  } catch {
    connection.textContent = 'The helper is unavailable.';
  }
}

share.addEventListener('change', sync);
label.addEventListener('change', sync);
document.querySelector('#send-now').addEventListener('click', sync);
