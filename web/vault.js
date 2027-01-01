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
  const folders = list.filter(r => ['editor', 'explorer'].includes(r.kind));
  const pages = list.filter(r => r.kind === 'tab');
  const pageOption = r => {
    const allowed = /^https:\/\/[^?#]+$/.test(r.target) || r.target.startsWith(location.origin + '/demo/');
    return `<option value="${r.id}" ${disabled(!allowed)}>${escapeHtml(r.name)}${allowed ? '' : ' · unavailable'}</option>`;
  };
  return `<section class="vault-choice"><h3>${icon('lock','small')} Keep offline <small>Optional</small></h3>
    ${state.protection?.locked ? '<p class="vault-issue">Vault locked. Unlock in the sidebar before choosing offline copies.</p>' : ''}
    <p>Save up to 20 files (64 MiB each) and one public page on this device.</p>
    ${files.length ? `<div class="vault-files">${files.map(r => `<label class="check-field">
      <input type="checkbox" name="offline-file" value="${r.id}"><span><strong>${escapeHtml(r.name)}</strong>
      <small title="${escapeHtml(r.target)}">${escapeHtml(r.target.split(/[\\/]/).slice(-2).join(' / '))}</small></span></label>`).join('')}</div>` : '<p>Add a document or supported VS Code file to keep a copy.</p>'}
    ${folders.length ? `<label class="field">Project folder<select name="folder"><option value="">No folder copy</option>${folders.map(r =>
      `<option value="${r.id}">${escapeHtml(r.name)}</option>`).join('')}</select>
      <small>Up to 256 MiB and 3,000 entries. Common credentials, links, .git and dependency folders are skipped. Review private files before saving.</small></label>` : ''}
    ${pages.length ? `<label class="field">Public page<select name="offline-page"><option value="">No webpage copy</option>
      ${pages.map(pageOption).join('')}</select>
      <small>Save a reader PDF, text and image. Signed-in content and external media are excluded.</small>
      ${state.captureInstalled === false ? state.mac ? '<small class="vault-issue">Use the Mac ZIP with Chrome or Edge to save webpages.</small>' : '<small class="vault-issue">Run Install Web Capture.cmd in this folder once for webpage copies, then refresh.</small>' : ''}</label>
      <small id="capture-target"></small>
      <label class="check-field"><input type="checkbox" name="layout"><span>Also save a layout PDF<small>Requests up to 12 same-site images and stylesheets. Scripts and signed-in sessions stay off.</small></span></label>` : ''}
    </section>`;
}

function vaultRow(row) {
  const available = row.roles.includes('copy');
  const formats = { copy: row.kind === 'tab' ? 'PDF' : 'Save copy', text: 'Text', preview: 'Image', layout: 'Layout PDF' };
  return `<li>${typeIcon(row.kind)}<div><strong>${escapeHtml(row.name)}</strong>
    <small class="${row.issue || row.label === 'Missing original' ? 'vault-issue' : available ? 'vault-good' : ''}">
      ${escapeHtml(row.label)}${available ? ' · ' + vaultBytes(row.size) : ''}${row.issue ? ' · ' + escapeHtml(row.issue) : ''}</small>
      ${row.warning ? '<small>' + escapeHtml(row.warning) + '</small>' : ''}</div>
    <div class="vault-formats">${available ? action('vault-history', 'Versions', 'clock', 'flat', `data-id="${row.id}"`) : ''}${row.roles.map(role => action('vault-copy', formats[role], '', 'flat',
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
  openSidePage('vault', false);
}

async function mountVaultPanel(host, project) {
  const at = selection(project).selected;
  if (!at) {
    host.innerHTML = `<div class="portable-summary"><strong>No snapshots saved yet</strong>
      <small>Save a snapshot with offline files or a project folder selected to use Offline recovery.</small></div>
      <div class="button-group">${action('vault-health-inline', 'Vault health', 'lock')}${action('vault-search-inline', 'Offline search', 'eye')}${action('vault-ssd-inline', 'SSD backup', 'folder')}</div>`;
    host.querySelector('[data-action="vault-health-inline"]')?.addEventListener('click', () => showVaultHealth(project));
    host.querySelector('[data-action="vault-search-inline"]')?.addEventListener('click', () => showOfflineSearch(project));
    host.querySelector('[data-action="vault-ssd-inline"]')?.addEventListener('click', () => showSsdRecovery(project));
    return;
  }
  const snapshot = project.snapshots.find(r => r.at === at) || project.snapshots[0];
  const request = { workspace: project.id, at: snapshot.at };
  host.innerHTML = '<p role="status">Loading offline copies…</p>';
  let data;
  try {
    data = await api('vault', request);
  } catch (error) {
    if (host.isConnected) host.innerHTML = `<p class="form-error" role="alert">${escapeHtml(error.message)}</p>`;
    return;
  }
  if (!host.isConnected || state.workspaceId !== project.id) return;
  host.innerHTML = `<div class="vault-page">
    <div class="vault-heading"><div><strong>${escapeHtml(snapshot.name)}</strong>
      <small>${localDate(snapshot.at)} · ${count(snapshot.offline || 0, 'offline copy', 'offline copies')}</small></div>
      <button id="vault-pin" type="button" class="button flat" data-action="vault-pin"
        aria-pressed="${data.pinned}" aria-label="Pin previews">${icon('lock', 'small')}<span aria-live="polite"></span></button></div>
    <p>Recover saved versions to a new folder and open them in priority order. Other local items use their original paths. Websites without copies are skipped.</p>
    <p>Teleport offline also replaces the working copy with this snapshot. Undo restores the previous list.</p>
    <div class="button-group vault-primary-actions">
      ${action('vault-folder','Recovered files','folder')}
      ${action('vault-teleport','Teleport offline','zap','',disabled(anyRestoreRunning()))}
      ${action('vault-go','Recover offline','play','primary',disabled(anyRestoreRunning()))}
    </div>
    <ol class="vault-list">${data.rows.map(vaultRow).join('')}</ol>
    <p id="vault-feedback" role="status" hidden></p>
    <div class="button-group">
      ${state.protection?.locked ? action('vault-unlock', 'Unlock vault', 'lock') :
        snapshot.offline ? action('vault-transfer', 'Export offline copies', 'folder', 'flat') : ''}
      ${action('vault-search-inline', 'Offline search', 'eye', 'flat')}
      ${action('vault-health-inline', 'Vault health', 'lock', 'flat')}
      ${action('vault-ssd-inline', 'SSD backup', 'folder', 'flat')}
    </div>
    <div id="vault-stats">${vaultSummary(data)}</div></div>`;
  const form = host.querySelector('.vault-page');
  const pin = form.querySelector('#vault-pin');
  const updatePin = () => {
    pin.setAttribute('aria-pressed', String(data.pinned));
    pin.querySelector('span').textContent = data.pinned ? 'Unpin previews' : 'Pin previews';
    form.querySelector('#preview-cache').textContent = vaultBytes(data.stats.cache);
  };
  updatePin();
  const feedback = form.querySelector('#vault-feedback');
  form.addEventListener('click', async event => {
    const button = event.target.closest('button[data-action^="vault-"]');
    if (!button || button.disabled) return;
    const { action: name, id, role } = button.dataset;
    if (name === 'vault-search-inline') return showOfflineSearch(project);
    if (name === 'vault-health-inline') return showVaultHealth(project);
    if (name === 'vault-ssd-inline') return showSsdRecovery(project);
    if (form.hasAttribute('aria-busy')) return;
    form.setAttribute('aria-busy', 'true');
    if (button !== pin) {
      button.disabled = true;
      feedback.hidden = true;
    }
    try {
      if (name === 'vault-history') return await showVersions(project, id, data.rows.find(row => row.id === id).name);
      if (name === 'vault-transfer') return transferDialog(project, snapshot.at);
      if (name === 'vault-unlock') return showProtection(project);
      if (button === pin) {
        data = await api(name, { ...request, pinned: !data.pinned });
        updatePin();
        return;
      }
      if (name === 'vault-teleport') {
        const result = await api('teleport', { ...request, offline: true });
        setState(result.state);
        selection(workspace()).selected = result.at;
        state.sidePage = null;
        render();
        await followRestore(workspace(), result.run, false);
        return;
      }
      if (name === 'vault-go') {
        const run = await api('restore', { ...request, offline: true });
        state.sidePage = null;
        render();
        await followRestore(project, run, false);
        return;
      }
      if (name === 'vault-folder') {
        await api(name, request);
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

function protectionLabel() {
  if (!state.protection?.encrypted) return 'Protect vault';
  return state.protection.locked ? 'Unlock vault' : 'Lock vault';
}

function showProtection(item) {
  const status = state.protection || {};
  const mode = !status.encrypted ? 'enable' : status.locked ? 'unlock' : 'lock';
  const password = mode !== 'lock';
  const caution = mode === 'enable'
    ? 'Encrypt all existing and future vault copies on this device. Keep a separate backup. A lost passphrase cannot be reset.'
    : mode === 'unlock' ? 'Unlock this vault for the current helper session.' : 'This pauses automatic file backups until you unlock the vault.';
  delete dialog.dataset.mode;
  const form = openDialog(protectionLabel(), `<p>${caution}</p>
    <small>Workspace metadata, temporary files and recovered exports remain readable. Encryption needs some extra disk space.</small>
    ${status.installed ? password ? passwordFields(mode === 'enable') : '' : '<p>Install the optional encryption dependency from the README, then restart ContextOS.</p>'}`,
    status.installed ? formButtons(mode === 'enable' ? 'Encrypt vault' : protectionLabel()) : '');
  if (status.installed) submitForm(form, async fields => {
    checkPassword(fields);
    setState(await api('vault-protect', { workspace: item.id, mode, password: fields.password }));
    render();
    toast(mode === 'lock' ? 'Vault locked.' : 'Encrypted vault unlocked.');
  });
}

function passwordFields(confirm) {
  return `<label class="field">Passphrase<input name="password" type="password" autocomplete="${confirm ? 'new-password' : 'current-password'}" required minlength="12" maxlength="256"><small>At least 12 characters</small></label>
    ${confirm ? '<label class="field">Confirm passphrase<input name="confirm" type="password" required autocomplete="new-password"></label>' : ''}`;
}

function checkPassword(fields) {
  if ('confirm' in fields && fields.password !== fields.confirm) throw new Error('The passphrases do not match.');
}

function transferDialog(item, at) {
  delete dialog.dataset.mode;
  const exporting = Boolean(at);
  if (!state.protection?.installed) return showProtection(item);
  const form = openDialog(exporting ? 'Export offline copies' : 'Import offline copies',
    (exporting ? `<p>This encrypted .ctxpack contains archived primary copies, folder contents, resource names and priorities. Review selected folders for secrets before sharing. Linked editor tabs and terminal folders inside the project travel with it. Account settings and app launch commands are excluded.</p>
      <small>Use a separate transfer passphrase. Maximum 256 MiB.</small>`
      : `<p>Import only a trusted transfer. Copies are extracted into Recovered and a separate workspace. Nothing opens automatically.</p>
        <label class="field">New workspace name<input name="name" maxlength="60" required></label>
        <label class="field">Transfer file<input name="target" required placeholder="Path to a .ctxpack file"></label>
        <div class="button-group">${action('pick-pack', 'Choose file', 'folder')}</div>`) +
      passwordFields(exporting), formButtons(exporting ? 'Create encrypted copy' : 'Import workspace'));
  form.querySelector('[data-action="pick-pack"]')?.addEventListener('click', async () => {
    try {
      const result = await api('pick-editor-file', { workspace: item.id });
      if (form.isConnected && result.selected) form.elements.target.value = result.target;
    } catch (error) { toast(error.message, true); }
  });
  submitForm(form, async fields => {
    checkPassword(fields);
    const result = await api(exporting ? 'vault-export' : 'vault-import',
      { workspace: item.id, at, password: fields.password, name: fields.name, target: fields.target });
    if (exporting) {
      openDialog('Transfer ready', `<p>${count(result.count, 'copy', 'copies')} saved. Send the passphrase separately.</p>
        <div class="repair-original"><small>${escapeHtml(result.path)}</small></div>`, action('reveal-pack', 'Recovered files', 'folder'));
      dialog.querySelector('[data-action="reveal-pack"]').onclick = () => api('vault-folder', { workspace: item.id }).catch(err => toast(err.message, true));
    } else {
      setState(result.state);
      setWorkspace(result.id);
      state.tab = 'workspace';
      render();
      toast('Imported offline copies into a new workspace.');
    }
  });
}

async function showVersions(item, id, name) {
  const request = {workspace: item.id, id};
  const data = await api('vault-history', request);
  const form = openDialog('Version history', `<div class="repair-original"><strong>${escapeHtml(name)}</strong>
    <small>Newest first. Save a separate copy or compare changes against the previous version.</small></div>
    ${data.members.length ? `<label class="field">File inside project<select name="member"><option value="">Entire folder</option>${data.members.map(m =>
      `<option value="${escapeHtml(m)}">${escapeHtml(m)}</option>`).join('')}</select></label>` : ''}
    <ol class="vault-list" id="versions"></ol><div id="version-diff-box"></div><p id="version-result" role="status"></p>`,
    action('back-to-vault', 'Offline recovery', 'lock'));
  if (typeof enhanceSelects === 'function') enhanceSelects(form);
  const list = form.querySelector('#versions');
  const diffBox = form.querySelector('#version-diff-box');
  const note = form.querySelector('#version-result');
  function renderDiff(diff) {
    if (diff.same) {
      diffBox.innerHTML = '<div class="version-diff"><div class="version-diff-head"><strong>No changes detected</strong><span>Identical content</span></div></div>';
      return;
    }
    if (diff.kind === 'tree') {
      const items = [
        ...diff.added_files.map(p => `<li class="diff-add"><span>+ ${escapeHtml(p)}</span><span>Added</span></li>`),
        ...diff.changed_files.map(p => `<li class="diff-meta"><span>~ ${escapeHtml(p)}</span><span>Modified</span></li>`),
        ...diff.removed_files.map(p => `<li class="diff-del"><span>- ${escapeHtml(p)}</span><span>Removed</span></li>`),
      ].join('') || '<li class="diff-meta"><span>No file list changes</span></li>';
      diffBox.innerHTML = `<div class="version-diff"><div class="version-diff-head"><strong>Folder diff</strong><span>${diff.unchanged_count} unchanged</span></div><ul class="version-diff-list">${items}</ul></div>`;
      return;
    }
    if (diff.kind === 'binary') {
      diffBox.innerHTML = `<div class="version-diff"><div class="version-diff-head"><strong>Binary file changed</strong><span>${vaultBytes(diff.older_size)} → ${vaultBytes(diff.newer_size)}</span></div></div>`;
      return;
    }
    const rows = diff.lines.map(line => {
      const cls = line.startsWith('+') && !line.startsWith('+++') ? 'diff-add'
        : line.startsWith('-') && !line.startsWith('---') ? 'diff-del'
        : line.startsWith('@@') || line.startsWith('---') || line.startsWith('+++') ? 'diff-meta' : '';
      return `<span class="diff-line ${cls}">${escapeHtml(line)}</span>`;
    }).join('');
    diffBox.innerHTML = `<div class="version-diff"><div class="version-diff-head"><strong>${escapeHtml(diff.member || name)}</strong><span>+${diff.added} / −${diff.removed}${diff.truncated ? ' · truncated' : ''}</span></div><pre>${rows}</pre></div>`;
  }
  function draw(rows, member) {
    diffBox.replaceChildren();
    list.innerHTML = rows.map((row, i) => `<li>${icon('clock', 'small')}<div><strong>${escapeHtml(row.name)}</strong>
      <small>${localDate(row.at)} · ${vaultBytes(row.size)}${row.same ? ' · Same as above' : ''}</small></div>
      <div class="vault-formats">${i < rows.length - 1 && !rows[i + 1].same ? action('version-diff', 'Diff', 'diff', 'flat', `data-index="${i}"`) : ''}${action('version-save', 'Save copy', 'save', 'flat', `data-index="${i}"`)}</div></li>`).join('');
    list.querySelectorAll('[data-action="version-save"]').forEach(button => button.onclick = async () => {
      button.disabled = true;
      try {
        const result = await api('vault-copy', {...request, member, role:'copy', at:rows[button.dataset.index].at});
        note.textContent = 'Saved a separate copy at ' + result.path;
      } catch (err) { note.textContent = err.message; }
      finally { button.disabled = false; }
    });
    list.querySelectorAll('[data-action="version-diff"]').forEach(button => button.onclick = async () => {
      const idx = Number(button.dataset.index);
      button.disabled = true;
      note.textContent = '';
      try {
        const diff = await api('vault-diff', { ...request, member, from_at: rows[idx + 1].at, to_at: rows[idx].at });
        renderDiff(diff);
      } catch (err) { note.textContent = err.message; }
      finally { button.disabled = false; }
    });
  }
  draw(data.versions, '');
  form.elements.member?.addEventListener('change', async event => {
    const member = event.target.value;
    list.replaceChildren();
    diffBox.replaceChildren();
    note.textContent = '';
    try {
      const result = await api('vault-history', {...request, member});
      if (form.elements.member.value === member) draw(result.versions, member);
    } catch (err) { note.textContent = err.message; }
  });
  form.querySelector('[data-action="back-to-vault"]').onclick = () => showVault(item).catch(err => toast(err.message, true));
}
