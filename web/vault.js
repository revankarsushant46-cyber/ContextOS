'use strict';

function vaultBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  const unit = bytes >= 1048576 ? 1048576 : 1024;
  return (bytes / unit).toLocaleString(undefined, { maximumFractionDigits: 1 }) + (unit === 1024 ? ' KiB' : ' MiB');
}

function archiveFiles(list) {
  return list.filter(r => ['pdf', 'document'].includes(r.kind) ||
    (r.kind === 'editor-file' && /\.(md|txt|py|js|ts|html|css|java|c|cpp|h|csv|json|ipynb|xlsx|pdf|docx?)$/i.test(r.target)));
}

function archiveChoices(project) {
  if (demoMode) return '';
  const list = resources(project);
  const files = archiveFiles(list);
  const pages = list.filter(r => r.kind === 'tab');
  const pageOption = r => {
    const allowed = /^https:\/\/[^?#]+$/.test(r.target) || r.target.startsWith(location.origin + '/demo/');
    return `<option value="${r.id}" ${disabled(!allowed)}>${escapeHtml(r.name)}${allowed ? '' : ' · unavailable'}</option>`;
  };
  return `<section class="vault-choice"><h3>${icon('lock','small')} Keep offline <small>Optional</small></h3>
    <p>Save up to 20 files (64 MiB each) and one public page on this device.</p>
    ${files.length ? `<div class="vault-files">${files.map(r => `<label class="check-field">
      <input type="checkbox" name="offline-file" value="${r.id}"><span><strong>${escapeHtml(r.name)}</strong>
      <small title="${escapeHtml(r.target)}">${escapeHtml(r.target.split(/[\\/]/).slice(-2).join(' / '))}</small></span></label>`).join('')}</div>` : '<p>Add a document or supported VS Code file to keep a copy.</p>'}
    ${pages.length ? `<label class="field">Public page<select name="offline-page"><option value="">No webpage copy</option>
      ${pages.map(pageOption).join('')}</select>
      <small>Save a reader PDF, text and image. Signed-in content and external media are excluded.</small>
      ${state.captureInstalled === false ? state.mac ? '<small class="vault-issue">Use the Mac ZIP with Chrome or Edge to save webpages.</small>' : '<small class="vault-issue">Run Install Web Capture.cmd in this folder once for webpage copies, then refresh.</small>' : ''}</label>
      <small id="capture-target"></small>` : ''}
    </section>`;
}

function vaultRow(row) {
  const available = row.roles.includes('copy');
  const formats = { copy: row.kind === 'tab' ? 'PDF' : 'Save copy', text: 'Text', preview: 'Image' };
  return `<li>${typeIcon(row.kind)}<div><strong>${escapeHtml(row.name)}</strong>
    <small class="${row.issue || row.label === 'Missing original' ? 'vault-issue' : available ? 'vault-good' : ''}">
      ${escapeHtml(row.label)}${available ? ' · ' + vaultBytes(row.size) : ''}${row.issue ? ' · ' + escapeHtml(row.issue) : ''}</small>
      ${row.warning ? '<small>Some extra formats could not be stored.</small>' : ''}</div>
    <div class="vault-formats">${row.roles.map(role => action('vault-copy', formats[role], '', 'flat',
      `data-role="${role}" data-id="${row.id}" aria-label="Save ${role} for ${escapeHtml(row.name)}"`)).join('')}</div></li>`;
}

function vaultSummary(data) {
  const { used, limit, saved, cache } = data.stats;
  return `<section class="vault-meter"><div><strong>Local vault</strong><span>${vaultBytes(used)} of ${vaultBytes(limit)}</span></div>
    <progress class="progress" value="${used}" max="${limit}" aria-label="Vault usage"></progress>
    <small class="vault-savings"><span>Deduplication savings · ${vaultBytes(saved)}</span><span>Removable previews · <span id="preview-cache">${vaultBytes(cache)}</span></span></small>
    <details><summary>Manage storage</summary>
      <p>The limit covers all workspaces. Only unpinned screenshots can be evicted, least recently used first. Recovered files are separate.</p>
      <div class="vault-limit"><label class="field">Limit in MiB<input id="vault-limit" type="number" min="1" max="102400" value="${limit / 1048576}"></label>
      ${action('vault-limit','Apply limit','','')}</div></details></section>`;
}

async function showVault(project) {
  const at = selection(project).selected;
  const snapshot = project.snapshots.find(r => r.at === at);
  const request = { workspace: project.id, at };
  let data = await api('vault', request);
  if (state.workspaceId !== project.id || selection(project).selected !== at) return;
  dialog.dataset.mode = 'vault';
  const form = openDialog('Offline recovery', `<div class="vault-heading"><div><strong>${escapeHtml(snapshot.name)}</strong>
      <small>${localDate(at)} · ${count(snapshot.offline || 0, 'offline copy', 'offline copies')}</small></div>
      <button id="vault-pin" type="button" class="button flat" data-action="vault-pin"
        aria-pressed="${data.pinned}" aria-label="Pin previews">${icon('lock', 'small')}<span aria-live="polite"></span></button></div>
    <p>Recover saved versions to a new folder and open them in priority order. Other local items use their original paths. Websites without copies are skipped.</p>
    <p>Teleport offline also replaces the working copy with this snapshot. Undo restores the previous list.</p>
    <ol class="vault-list">${data.rows.map(vaultRow).join('')}</ol><p id="vault-feedback" role="status" hidden></p>
    <div id="vault-stats">${vaultSummary(data)}</div>`,
    action('vault-folder','Recovered files','folder') +
    action('vault-teleport','Teleport offline','zap','',disabled(anyRestoreRunning())) +
    action('vault-go','Recover offline','play','primary',disabled(anyRestoreRunning())));
  const pin = form.querySelector('#vault-pin');
  const updatePin = () => {
    pin.setAttribute('aria-pressed', String(data.pinned));
    pin.querySelector('span').textContent = data.pinned ? 'Unpin previews' : 'Pin previews';
    form.querySelector('#preview-cache').textContent = vaultBytes(data.stats.cache);
  };
  updatePin();
  const feedback = form.querySelector('#vault-feedback');
  form.addEventListener('submit', e => e.preventDefault());
  form.addEventListener('click', async event => {
    const button = event.target.closest('button[data-action^="vault-"]');
    if (!button || button.disabled) return;
    const { action: name, id, role } = button.dataset;
    if (form.hasAttribute('aria-busy')) return;
    form.setAttribute('aria-busy', 'true');
    if (button !== pin) {
      button.disabled = true;
      feedback.hidden = true;
    }
    try {
      if (button === pin) {
        data = await api(name, { ...request, pinned: !data.pinned });
        updatePin();
        return;
      }
      if (name === 'vault-teleport') {
        const result = await api('teleport', { ...request, offline: true });
        setState(result.state);
        selection(workspace()).selected = result.at;
        if (form.isConnected) dialog.close();
        await followRestore(workspace(), result.run, false);
        return;
      }
      if (name === 'vault-go') {
        const run = await api('restore', { ...request, offline: true });
        if (form.isConnected) dialog.close();
        await followRestore(project, run, false);
        return;
      }
      if (name === 'vault-folder') {
        await api(name,request);
        return;
      }
      if (name === 'vault-copy') {
        const result = await api(name, { ...request, id, role });
        feedback.textContent = 'Saved a separate copy at ' + result.path;
      } else {
        const mib = form.querySelector('#vault-limit').valueAsNumber;
        data = await api(name, { ...request, mib });
        feedback.textContent = 'Storage limit updated.';
        form.querySelector('.vault-list').innerHTML = data.rows.map(vaultRow).join('');
        form.querySelector('#vault-stats').innerHTML = vaultSummary(data);
        form.querySelector('.vault-meter details').open = true;
      }
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      form.removeAttribute('aria-busy');
      button.disabled = false;
    }
    feedback.hidden = false;
    feedback.scrollIntoView({ block: 'nearest' });
  });
}
