'use strict';

function setupStatusLabel(status) {
  return ({ ready: 'Ready', warning: 'Check', missing: 'Missing', optional: 'Optional' })[status] || status;
}

async function showSetupCheck(item) {
  dialog.dataset.mode = 'portable';
  const form = openDialog('Setup & portable demo', '<p role="status">Checking your local environment…</p>');
  const body = form.querySelector('.form-body');
  let report;
  try {
    report = await api('setup-check', {});
  } catch (error) {
    body.innerHTML = `<p class="form-error" role="alert">${escapeHtml(error.message)}</p>`;
    return;
  }
  if (!form.isConnected) return;
  const rows = report.checks.map(check => `
    <li class="setup-row setup-${escapeHtml(check.status)}">
      <span class="setup-badge">${escapeHtml(setupStatusLabel(check.status))}</span>
      <div><strong>${escapeHtml(check.label)}</strong><small>${escapeHtml(check.detail)}</small></div>
    </li>`).join('');
  body.innerHTML = `
    <div class="portable-summary">
      <strong>${report.summary.ready} of ${report.summary.total} checks ready</strong>
      <small>${report.summary.warnings ? count(report.summary.warnings, 'item needs attention', 'items need attention') : 'Core environment looks good.'}</small>
    </div>
    <ul class="setup-list">${rows}</ul>
    <section class="portable-box">
      <h3>Isolated Vigilant demo</h3>
      <p>Create or reset a separate <strong>Vigilant Demo</strong> workspace with the two sample snapshots (priorities 100, 90, 65, 55, 45, 30). Personal workspaces stay untouched.</p>
      <div class="button-group">
        ${action('reset-demo', 'Reset Vigilant demo', 'redo')}
      </div>
    </section>
    <section class="portable-box">
      <h3>Portable workspace transfer</h3>
      <p>Export the selected workspace with relative project paths and review every URL and absolute path before saving. Credentials, pairing keys, activity history and unselected workspaces are excluded.</p>
      <div class="button-group">
        ${action('export-workspace', `Export ${item.name}`, 'save')}
        ${action('import-workspace', 'Import workspace', 'folder')}
      </div>
    </section>
    <section class="portable-box">
      <h3>Offline search, vault health &amp; SSD recovery</h3>
      <p>Search archived files and webpage text locally with in-memory FTS5, verify vault integrity and dedup savings, or create a checksum-verified backup on an external SSD.</p>
      <div class="button-group">
        ${action('offline-search', 'Offline search', 'eye')}
        ${action('vault-health', 'Vault health', 'lock')}
        ${action('ssd-recovery', 'SSD backup', 'folder')}
      </div>
    </section>
    <p class="form-error" role="alert" hidden></p>`;

  form.querySelector('[data-action="offline-search"]').addEventListener('click', () => showOfflineSearch(item));
  form.querySelector('[data-action="vault-health"]').addEventListener('click', () => showVaultHealth(item));
  form.querySelector('[data-action="ssd-recovery"]').addEventListener('click', () => showSsdRecovery(item));

  form.querySelector('[data-action="reset-demo"]').addEventListener('click', async event => {
    const button = event.currentTarget;
    if (!window.confirm('Create or reset the isolated Vigilant Demo workspace? Your personal workspaces will not be modified.')) return;
    button.disabled = true;
    try {
      const result = await api('reset-demo', { confirm: true });
      setState(result.state);
      setWorkspace(result.id);
      state.tab = 'workspace';
      dialog.close();
      render();
      toast(result.replaced ? 'Vigilant Demo workspace reset.' : 'Isolated Vigilant Demo workspace created.');
    } catch (error) {
      toast(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
  form.querySelector('[data-action="export-workspace"]').addEventListener('click', () => showExportWorkspace(item));
  form.querySelector('[data-action="import-workspace"]').addEventListener('click', () => showImportWorkspace(item));
}

function downloadJsonBundle(name, bundle) {
  const safeName = (name || 'workspace').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'workspace';
  const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${safeName}.ctxws.json`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderReviewSection(title, emptyText, items, formatter) {
  if (!items.length) return `<details class="review-group"><summary>${escapeHtml(title)} <span>0</span></summary><p>${escapeHtml(emptyText)}</p></details>`;
  return `<details class="review-group" open><summary>${escapeHtml(title)} <span>${items.length}</span></summary>
    <ul class="review-list">${items.map(formatter).join('')}</ul></details>`;
}

async function showExportWorkspace(item) {
  dialog.dataset.mode = 'portable';
  let preview;
  const form = openDialog(`Export ${item.name}`, '<p role="status">Preparing export review…</p>');
  const body = form.querySelector('.form-body');

  async function refresh(projectRoot) {
    body.innerHTML = '<p role="status">Building export review…</p>';
    const payload = { workspace: item.id };
    if (projectRoot !== undefined) payload.project_root = projectRoot;
    try {
      preview = await api('export-workspace-preview', payload);
    } catch (error) {
      body.innerHTML = `<p class="form-error" role="alert">${escapeHtml(error.message)}</p>
        <div class="button-group">${action('back-setup', 'Back', 'back')}</div>`;
      body.querySelector('[data-action="back-setup"]').onclick = () => showSetupCheck(item);
      return;
    }
    if (!form.isConnected) return;
    body.innerHTML = `
      <div class="portable-summary">
        <strong>${count(preview.resource_count, 'resource')} · ${count(preview.snapshot_count, 'snapshot')}</strong>
        <small>Review paths and URLs below before downloading the portable workspace file.</small>
      </div>
      <div class="portable-root-row">
        <label class="field">Project root for relative paths
          <input id="export-root" type="text" value="${escapeHtml(preview.project_root)}" placeholder="Leave blank to keep original paths">
        </label>
        ${action('refresh-export', 'Recheck paths', 'redo')}
      </div>
      ${renderReviewSection('Relative paths (portable)', 'No files or folders matched the project root.', preview.relative_paths,
        row => `<li><strong>${escapeHtml(row.name)}</strong><small>${escapeHtml(row.relative)}</small></li>`)}
      ${renderReviewSection('Absolute paths (device-specific)', 'No absolute local paths included.', preview.absolute_paths,
        row => `<li><strong>${escapeHtml(row.name)}</strong><small>${escapeHtml(row.target)}</small></li>`)}
      ${renderReviewSection('URLs to review', 'No browser tab URLs included.', preview.urls,
        row => `<li><strong>${escapeHtml(row.name)}${row.demo ? ' · demo' : ''}</strong><small>${escapeHtml(row.target)}</small></li>`)}
      <div class="portable-excluded">
        <strong>Excluded automatically</strong>
        <small>${escapeHtml(preview.excluded.join(' · '))}</small>
      </div>
      <p class="form-error" role="alert" hidden></p>`;

    body.querySelector('[data-action="refresh-export"]').onclick = () => {
      refresh(body.querySelector('#export-root').value);
    };
    const footer = form.querySelector('.dialog-actions') || form.appendChild(Object.assign(document.createElement('div'), { className: 'dialog-actions' }));
    footer.innerHTML = action('back-setup', 'Setup & demo', 'back', 'flat') + action('download-export', 'Download .ctxws.json', 'save', 'primary');
    footer.querySelector('[data-action="back-setup"]').onclick = () => showSetupCheck(item);
    footer.querySelector('[data-action="download-export"]').onclick = () => {
      downloadJsonBundle(preview.workspace_name, preview.bundle);
      toast('Portable workspace exported.');
    };
  }

  await refresh();
}

function showImportWorkspace(item) {
  dialog.dataset.mode = 'portable';
  let loadedBundle = null;
  let loadedPreview = null;
  const form = openDialog('Import portable workspace', `
    <p>Choose a <code>.ctxws.json</code> workspace export. ContextOS will review its URLs and paths and ask you to confirm a replacement project root before creating a new workspace.</p>
    <label class="field">Workspace export file
      <input id="import-bundle-file" type="file" accept=".json,.ctxws.json,application/json">
    </label>
    <div id="import-review"></div>`, '');
  const fileInput = form.querySelector('#import-bundle-file');
  const review = form.querySelector('#import-review');
  const errorBox = form.querySelector('.form-error');

  function setError(message) {
    errorBox.textContent = message;
    errorBox.hidden = !message;
  }

  fileInput.addEventListener('change', async () => {
    setError('');
    loadedBundle = null;
    loadedPreview = null;
    const file = fileInput.files?.[0];
    if (!file) { review.innerHTML = ''; return; }
    if (file.size > 1024 * 1024) {
      review.innerHTML = '';
      setError('Choose a workspace export file smaller than 1 MiB.');
      return;
    }
    try {
      const parsed = JSON.parse(await file.text());
      const preview = await api('import-workspace-preview', { bundle: parsed });
      loadedBundle = parsed;
      loadedPreview = preview;
      const hint = preview.source_root_name ? ` (originally under "${preview.source_root_name}")` : '';
      review.innerHTML = `
        <div class="portable-summary">
          <strong>${escapeHtml(preview.suggested_name)} · ${count(preview.resource_count, 'resource')} · ${count(preview.snapshot_count, 'snapshot')}</strong>
          <small>${preview.needs_root ? `Relative paths need a local folder${escapeHtml(hint)}.` : 'No relative paths require remapping.'}</small>
        </div>
        <label class="field">New workspace name
          <input name="name" required maxlength="60" value="${escapeHtml(preview.suggested_name + ' (Imported)')}">
        </label>
        ${preview.needs_root ? `
        <div class="portable-root-row">
          <label class="field">Replacement project root
            <input name="project_root" required placeholder="Select the folder on this device${escapeHtml(hint)}">
          </label>
          ${action('pick-import-root', 'Choose folder', 'folder')}
        </div>
        <label class="check-field"><input type="checkbox" name="confirm_root" required>
          <span><strong>I confirm this replacement project root</strong><small>Relative project files and folders will point here before you restore.</small></span></label>` : ''}
        ${renderReviewSection('Relative paths to remap', 'None.', preview.relative_samples,
          row => `<li><strong>${escapeHtml(row.name)}</strong><small>${escapeHtml(row.path)}</small></li>`)}
        ${renderReviewSection('Absolute paths kept as-is', 'None.', preview.absolute_paths,
          row => `<li><strong>${escapeHtml(row.name)}</strong><small>${escapeHtml(row.target)}</small></li>`)}
        ${renderReviewSection('URLs in this workspace', 'None.', preview.urls,
          row => `<li><strong>${escapeHtml(row.name)}${row.demo ? ' · remapped to local demo' : ''}</strong><small>${escapeHtml(row.target)}</small></li>`)}
        <div class="dialog-actions import-inline-actions">${formButtons('Import into new workspace')}</div>`;

      review.querySelector('[data-action="pick-import-root"]')?.addEventListener('click', async event => {
        const button = event.currentTarget;
        button.disabled = true;
        try {
          const picked = await api('pick-folder', { workspace: item.id });
          if (form.isConnected && picked.selected) form.elements.project_root.value = picked.target;
        } catch (error) {
          toast(error.message, true);
        } finally {
          button.disabled = false;
        }
      });
    } catch (error) {
      review.innerHTML = '';
      setError(error.message || 'Could not read that workspace export file.');
    }
  });

  submitForm(form, async fields => {
    if (!loadedBundle || !loadedPreview) throw new Error('Choose a valid .ctxws.json workspace export file first.');
    const result = await api('import-workspace', {
      bundle: loadedBundle,
      name: fields.name,
      project_root: fields.project_root || '',
      confirm_root: fields.confirm_root === 'on',
    });
    setState(result.state);
    setWorkspace(result.id);
    state.tab = 'workspace';
    render();
    const { snapshots, ready, missing } = result.summary;
    toast(`Imported ${count(snapshots, 'snapshot')}: ${ready} ready, ${missing} missing.`);
  });
}

function showOfflineSearch(item) {
  dialog.dataset.mode = 'portable';
  const form = openDialog('Offline full-text search', `
    <p>Searches archived text/code files, project folders and saved webpage reader text using an in-memory SQLite FTS5 index. Nothing decrypted is written to disk.</p>
    <div class="portable-root-row">
      <label class="field">Search archived content
        <input name="query" required maxlength="200" placeholder="e.g. health endpoint, heap, deadline" autofocus>
      </label>
      <button type="submit" class="button primary">Search</button>
    </div>
    <label class="check-field"><input type="checkbox" name="current_only"><span><strong>Search only ${escapeHtml(item.name)}</strong></span></label>
    <div id="search-results"><p class="form-note">Enter keywords to scan archived snapshots.</p></div>`,
    action('back-setup', 'Setup & demo', 'back', 'flat'));
  form.querySelector('[data-action="back-setup"]').onclick = () => showSetupCheck(item);
  const resultsBox = form.querySelector('#search-results');
  const errorBox = form.querySelector('.form-error');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    errorBox.hidden = true;
    const fields = Object.fromEntries(new FormData(form));
    resultsBox.innerHTML = '<p role="status">Indexing &amp; searching offline vault…</p>';
    try {
      const payload = { query: fields.query, limit: 25 };
      if (fields.current_only === 'on') payload.workspace = item.id;
      const data = await api('search', payload);
      if (!data.results.length) {
        resultsBox.innerHTML = `<div class="portable-summary"><strong>No matches found</strong><small>${count(data.indexed, 'archived text item')} indexed.</small></div>`;
        return;
      }
      resultsBox.innerHTML = `<div class="portable-summary"><strong>${count(data.results.length, 'match', 'matches')}</strong><small>${count(data.indexed, 'archived text item')} indexed in RAM.</small></div>
        <ul class="review-list">${data.results.map(r => `<li>
          <strong>${escapeHtml(r.resource_name)} · ${escapeHtml(r.member)}</strong>
          <small>${escapeHtml(r.workspace_name)} — ${escapeHtml(r.snapshot_name)}</small>
          <small>${escapeHtml(r.snippet)}</small></li>`).join('')}</ul>`;
    } catch (error) {
      resultsBox.innerHTML = '';
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    }
  });
}

async function showVaultHealth(item, verify = false) {
  dialog.dataset.mode = 'portable';
  const form = openDialog('Vault storage & health', `<p role="status">${verify ? 'Verifying SHA-256 checksums for every blob…' : 'Inspecting local vault…'}</p>`,
    action('back-setup', 'Setup & demo', 'back', 'flat'));
  form.querySelector('[data-action="back-setup"]').onclick = () => showSetupCheck(item);
  const body = form.querySelector('.form-body');
  let data;
  try {
    data = await api('vault-health', { verify });
  } catch (error) {
    body.innerHTML = `<p class="form-error" role="alert">${escapeHtml(error.message)}</p>`;
    return;
  }
  if (!form.isConnected) return;
  const i = data.integrity;
  const integrityText = i.checked
    ? `${i.verified} verified · ${i.corrupt.length} corrupt`
    : i.locked ? 'Vault locked — unlock to verify hashes' : 'Not yet verified this check';
  body.innerHTML = `
    <div class="portable-summary">
      <strong>${data.healthy ? 'Vault healthy' : 'Vault needs attention'} · ${vaultBytes(data.stats.used)} of ${vaultBytes(data.stats.limit)} (${data.utilization_percent}%)</strong>
      <small>Deduplication saved ${vaultBytes(data.stats.saved)} (${data.dedup_ratio_percent}%) across ${count(data.total_references, 'reference')}.</small>
    </div>
    <ul class="setup-list">
      <li class="setup-row setup-${data.stats.unique ? 'ready' : 'optional'}"><span class="setup-badge">${data.stats.unique}</span><div><strong>Unique SHA-256 blobs</strong><small>Shared across snapshots automatically</small></div></li>
      <li class="setup-row setup-${data.orphans.count ? 'warning' : 'ready'}"><span class="setup-badge">${data.orphans.count}</span><div><strong>Orphaned blobs</strong><small>${vaultBytes(data.orphans.bytes)} unreferenced on disk</small></div></li>
      <li class="setup-row setup-${data.missing.count ? 'missing' : 'ready'}"><span class="setup-badge">${data.missing.count}</span><div><strong>Missing blobs</strong><small>${data.missing.count ? 'Referenced by snapshots but missing on disk' : 'All referenced copies are present'}</small></div></li>
      <li class="setup-row setup-${i.corrupt.length ? 'missing' : i.checked ? 'ready' : 'optional'}"><span class="setup-badge">${i.checked ? 'Checked' : 'Idle'}</span><div><strong>Cryptographic integrity</strong><small>${escapeHtml(integrityText)}</small></div></li>
    </ul>
    <details class="review-group" open><summary>Storage by workspace <span>${data.workspaces.length}</span></summary>
      <ul class="review-list">${data.workspaces.map(w => `<li><strong>${escapeHtml(w.name)}</strong><small>${count(w.snapshots, 'snapshot')} · ${count(w.offline_copies, 'offline copy', 'offline copies')} · ${vaultBytes(w.unique_bytes)}</small></li>`).join('')}</ul>
    </details>
    <div class="button-group">
      ${action('verify-vault-hashes', 'Verify all SHA-256 hashes', 'check', 'primary', disabled(data.locked))}
      ${data.orphans.count ? action('prune-orphans', `Prune ${data.orphans.count} orphan(s)`, 'redo') : ''}
    </div>
    <p class="form-error" role="alert" hidden></p>`;
  body.querySelector('[data-action="verify-vault-hashes"]').onclick = () => showVaultHealth(item, true);
  body.querySelector('[data-action="prune-orphans"]')?.addEventListener('click', async () => {
    if (!window.confirm(`Delete ${data.orphans.count} unreferenced blob(s) (${vaultBytes(data.orphans.bytes)})?`)) return;
    try {
      const res = await api('vault-prune', { confirm: true });
      toast(`Removed ${res.removed} orphan(s), reclaimed ${vaultBytes(res.reclaimed_bytes)}.`);
      showVaultHealth(item);
    } catch (error) { toast(error.message, true); }
  });
}

function showSsdRecovery(item) {
  dialog.dataset.mode = 'portable';
  const form = openDialog('SSD disaster recovery', `
    <p>Copy your workspace metadata and content-addressed vault (preserving encryption if enabled) to an external SSD with a SHA-256 <code>MANIFEST.json</code>. API keys and pairing tokens stay excluded.</p>
    <div class="portable-root-row">
      <label class="field">Backup destination folder (SSD)
        <input id="ssd-dest" type="text" placeholder="e.g. E:\\ContextOS-Backups">
      </label>
      ${action('pick-ssd-dest', 'Choose folder', 'folder')}
    </div>
    <div class="button-group">${action('run-ssd-backup', 'Create verified backup', 'save', 'primary')}</div>
    <div class="portable-divider">
      <div class="portable-root-row">
        <label class="field">Verify or restore existing backup folder
          <input id="ssd-check" type="text" placeholder="Path to ContextOS-Backup-YYYYMMDD-HHMMSS">
        </label>
        ${action('pick-ssd-check', 'Choose folder', 'folder')}
      </div>
      <div class="button-group">${action('run-ssd-verify', 'Verify & preview restore', 'check')}</div>
    </div>
    <div id="ssd-result"></div>`, action('back-setup', 'Setup & demo', 'back', 'flat'));
  form.querySelector('[data-action="back-setup"]').onclick = () => showSetupCheck(item);
  const out = form.querySelector('#ssd-result');
  const err = form.querySelector('.form-error');

  const wirePicker = (btn, input) => {
    form.querySelector(`[data-action="${btn}"]`).onclick = async () => {
      try {
        const picked = await api('pick-folder', { workspace: item.id });
        if (form.isConnected && picked.selected) form.querySelector(input).value = picked.target;
      } catch (e) { toast(e.message, true); }
    };
  };
  wirePicker('pick-ssd-dest', '#ssd-dest');
  wirePicker('pick-ssd-check', '#ssd-check');

  form.querySelector('[data-action="run-ssd-backup"]').onclick = async event => {
    err.hidden = true;
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const target = form.querySelector('#ssd-dest').value.trim();
      const res = await api('ssd-backup', { target });
      form.querySelector('#ssd-check').value = res.path;
      out.innerHTML = `<div class="portable-summary"><strong>Backup created</strong><small>${escapeHtml(res.path)} · ${count(res.file_count, 'file')} · ${vaultBytes(res.total_bytes)}</small></div>`;
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    } finally { button.disabled = false; }
  };
  form.querySelector('[data-action="run-ssd-verify"]').onclick = async event => {
    err.hidden = true;
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const target = form.querySelector('#ssd-check').value.trim();
      const res = await api('ssd-verify', { target });
      const wsMeta = res.workspace_count != null
        ? ` · ${count(res.workspace_count, 'workspace')} · ${count(res.snapshot_count, 'snapshot')}`
        : '';
      const encMeta = res.encrypted ? ' · Encrypted vault' : '';
      if (!res.valid || res.workspace_count == null) {
        out.innerHTML = `<div class="portable-summary"><strong>${res.valid ? 'Backup valid (no workspace file)' : 'Backup damaged'}</strong><small>${res.verified_files}/${res.total_files} verified · ${res.missing_files.length} missing · ${res.corrupt_files.length} corrupt${wsMeta}</small></div>`;
        return;
      }
      out.innerHTML = `
        <div class="portable-summary">
          <strong>Backup valid and ready to restore</strong>
          <small>${res.verified_files}/${res.total_files} verified · ${vaultBytes(res.total_bytes)}${wsMeta}${encMeta}</small>
        </div>
        <div class="portable-box">
          <label class="check-field"><input id="ssd-confirm-restore" type="checkbox"><span><strong>Confirm restore</strong><small>Replace my current local workspaces and vault with this verified backup. Local API keys and extension pairing stay untouched.</small></span></label>
          <div class="button-group">${action('run-ssd-restore', 'Restore from backup', 'refresh', 'primary')}</div>
        </div>`;
      const confirmBox = out.querySelector('#ssd-confirm-restore');
      const restoreBtn = out.querySelector('[data-action="run-ssd-restore"]');
      restoreBtn.disabled = true;
      confirmBox.onchange = () => { restoreBtn.disabled = !confirmBox.checked; };
      restoreBtn.onclick = async () => {
        err.hidden = true;
        restoreBtn.disabled = true;
        try {
          const restored = await api('ssd-restore', { target: res.path, confirm: true });
          setState(restored.state);
          render();
          const lockNote = restored.locked ? ' · Unlock vault in Offline recovery to access encrypted copies.' : '';
          out.innerHTML = `<div class="portable-summary"><strong>Restore complete</strong><small>${count(restored.workspace_count, 'workspace')} · ${count(restored.snapshot_count, 'snapshot')} · ${count(restored.file_count, 'file')} (${vaultBytes(restored.total_bytes)})${lockNote}</small></div>`;
          toast('SSD backup restored.');
        } catch (restoreErr) {
          err.textContent = restoreErr.message;
          err.hidden = false;
          restoreBtn.disabled = !confirmBox.checked;
        }
      };
    } catch (e) {
      err.textContent = e.message;
      err.hidden = false;
    } finally { button.disabled = false; }
  };
}
