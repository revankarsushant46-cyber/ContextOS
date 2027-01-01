'use strict';

// Unified live pipeline backed by /api/lab-state.
// Renders inside the dedicated resizable right-section panel (keeping the sidebar pinned).
function showRestoreLab(project) {
  openSidePage('lab', true);
}

function mountRestoreLab(host, project) {
  const selected = selection(project).selected;
  const hasSnapshots = project.snapshots.length > 0;
  host.innerHTML = `<div class="lab-page">
    ${hasSnapshots ? `<label class="field lab-picker">Snapshot
      <select id="lab-snapshot">${snapshotOptions(project, selected)}</select>
    </label>` : '<p class="lab-note">No snapshots saved yet. Live tree, hash table, stacks and FIFO queue are still active below.</p>'}
    <div id="lab-content"></div></div>`;
  enhanceSelects(host);
  const picker = host.querySelector('#lab-snapshot');
  const content = host.querySelector('#lab-content');
  let request = 0;
  let stopPlayback;

  async function load(candidate) {
    stopPlayback?.();
    const version = ++request;
    const at = picker?.value || '';
    const current = () => version === request && host.isConnected;
    if (!candidate) content.innerHTML = '<p role="status">Reading live helper structures…</p>';
    try {
      const stateData = await api('lab-state', { workspace: project.id, at, ...(candidate ? { candidate } : {}) });
      if (!current()) return;
      renderPipeline(content, stateData, project, load);
      if (stateData.avl.total_snapshots && stateData.avl.path.length) {
        content.insertAdjacentHTML('beforeend', lookupPath(stateData.avl.path, project.snapshots, stateData.avl.tree_height));
      }
      if (!stateData.heap.frames.length) {
        content.insertAdjacentHTML('beforeend', '<p role="status" class="lab-note">Save a non-empty snapshot to trace AVL lookup and max-heap removals.</p>');
        return;
      }
      stopPlayback = mountHeapReplay(content, stateData.heap);
    } catch (error) {
      if (!current()) return;
      content.innerHTML = `<p role="alert">${escapeHtml(error.message)}</p>${action('retry-trace', 'Retry', 'redo')}`;
      content.querySelector('button').addEventListener('click', () => load());
    }
  }

  picker?.addEventListener('change', () => load());
  load();
  return () => stopPlayback?.();
}

function renderPipeline(content, data, project, reload) {
  const groups = data.tree.children.map(group =>
    `<li><strong>${escapeHtml(group.name)}</strong><span>${group.children.length}</span></li>`).join('');
  const undoTop = data.stacks.undo.map(f => `<li>#${f.depth} · ${count(f.count, 'item')}</li>`).join('') || '<li>Empty</li>';
  const redoTop = data.stacks.redo.map(f => `<li>#${f.depth} · ${count(f.count, 'item')}</li>`).join('') || '<li>Empty</li>';
  const pendingJobs = data.fifo.pending.map(j => `<li>${escapeHtml(j.name || 'Save')} · queued</li>`).join('');
  const recentJobs = data.fifo.recent.map(j =>
    `<li>${escapeHtml(j.name || 'Save')} · ${escapeHtml(j.reused ? 'Reused' : j.status)}</li>`).join('');
  const queueHtml = (pendingJobs + recentJobs) || '<li>Queue idle</li>';
  const dup = data.hash_table.check;
  const dupMessage = dup?.error
    ? `<small class="lab-dup-result error">${escapeHtml(dup.error)}</small>`
    : dup
      ? `<small class="lab-dup-result ${dup.duplicate ? 'error' : 'ok'}">${dup.duplicate ? 'Duplicate blocked' : 'Unique key'} · <code>${escapeHtml(dup.key)}</code></small>`
      : '';
  const sampleTarget = project.tree.children.flatMap(g => g.children)[0]?.target || '';
  const sampleKind = project.tree.children.flatMap(g => g.children)[0]?.kind || 'tab';

  content.innerHTML = `
    <details class="lab-pipeline" open>
      <summary>${icon('layers', 'small')}Live workspace pipeline
        <span>Tree · Hash · Stacks · FIFO</span>${icon('chevron', 'small')}</summary>
      <div class="lab-pipeline-grid">
        <article class="lab-stage-card">
          <h4>General tree</h4>
          <ul class="lab-mini-list">${groups}</ul>
        </article>
        <article class="lab-stage-card">
          <h4>Two stacks</h4>
          <div class="lab-stacks-pair">
            <div><strong>Undo (${data.stacks.undo_depth})</strong><ul class="lab-mini-list">${undoTop}</ul></div>
            <div><strong>Redo (${data.stacks.redo_depth})</strong><ul class="lab-mini-list">${redoTop}</ul></div>
          </div>
        </article>
        <article class="lab-stage-card">
          <h4>FIFO queue</h4>
          <ul class="lab-mini-list">${queueHtml}</ul>
        </article>
        <article class="lab-stage-card lab-stage-wide">
          <div class="lab-stage-head">
            <h4>Hash table</h4>
            <span>${count(data.hash_table.count, 'resource key')} · ${count(data.hash_table.vault_unique, 'vault blob')}</span>
          </div>
          <div class="lab-dup-row">
            <label class="field">Type
              <select id="lab-dup-kind" aria-label="Candidate type">
                ${[['tab', 'Tab'], ['editor', 'Editor'], ['editor-file', 'Editor file'], ['pdf', 'PDF'], ['document', 'Document'], ['terminal', 'Terminal'], ['explorer', 'Folder'], ['application', 'App']]
                  .map(([value, label]) => `<option value="${value}"${sampleKind === value ? ' selected' : ''}>${label}</option>`).join('')}
              </select>
            </label>
            <label class="field">URL or path
              <input id="lab-dup-target" type="text" value="${escapeHtml(sampleTarget)}" placeholder="URL or path to test">
            </label>
            <button type="button" class="button" id="lab-dup-check">Check</button>
          </div>
          ${dupMessage}
        </article>
      </div>
    </details>`;

  enhanceSelects(content);

  content.querySelector('#lab-dup-check')?.addEventListener('click', () => {
    const kind = content.querySelector('#lab-dup-kind').value;
    const target = content.querySelector('#lab-dup-target').value;
    reload({ kind, name: 'Duplicate probe', target });
  });
}

function lookupPath(path, snapshots, treeHeight) {
  const names = new Map(snapshots.map(saved => [saved.at, saved.name]));
  const steps = path.map((at, i) => {
    const next = path[i + 1];
    const direction = next < at ? 'Earlier · left' : 'Later · right';
    return `<li><span class="lookup-node" title="${escapeHtml(at)}">
      <strong>${escapeHtml(names.get(at) || localDate(at))}</strong>
      <time datetime="${escapeHtml(at)}">${escapeHtml(timelineDate.format(new Date(at)))} · ${escapeHtml(sessionClock.format(new Date(at)))}</time></span>
      ${next ? `<span class="lookup-direction">${direction} ${icon('arrow', 'small')}</span>` : icon('status', 'small')}</li>`;
  });
  const heightLabel = Number.isInteger(treeHeight) ? ` · height ${treeHeight}` : '';
  return `<details class="lab-path" open><summary>${icon('tree', 'small')}AVL lookup
    <span>${count(path.length, 'node')} visited${heightLabel}</span>${icon('chevron', 'small')}</summary>
    <ol>${steps.join('')}</ol></details>`;
}

function mountHeapReplay(content, { resources, frames }) {
  const total = frames.length;
  const items = frames.map(frame => resources[frame[0]]);
  const rows = items.map((item, index) => `<li><button type="button" data-step="${index}" title="Jump to ${escapeHtml(item.name)}">
      <span class="lab-number">${index + 1}</span>${icon(kinds[item.kind].icon, 'small')}
      <span>${escapeHtml(item.name)}</span><strong>${item.priority}</strong>
    </button></li>`);
  content.insertAdjacentHTML('beforeend', `
    <div class="lab-layout">
      <section class="lab-heap" aria-labelledby="lab-heap-title">
        <div class="lab-heading"><h3 id="lab-heap-title">Max heap</h3><span id="lab-remaining"></span></div>
        <div class="heap-stage" aria-hidden="true"></div>
        <p class="heap-caption" role="status"></p>
      </section>
      <div class="lab-controls">
        ${iconAction('lab-back', 'Previous step', 'back')}
        ${action('lab-play', 'Play', 'play', 'primary')}
        ${iconAction('lab-next', 'Next step', 'next')}
        <input type="range" min="0" max="${total}" value="0" aria-label="Resources popped">
        <span class="lab-counter"></span>
      </div>
      <section class="lab-order" aria-labelledby="lab-order-title">
        <div class="lab-heading"><h3 id="lab-order-title">Restore order</h3><span>Priority</span></div>
        <ol>${rows.join('')}</ol>
      </section>
    </div>
    <p class="lab-note">${icon('eye', 'small')}Simulation only. No apps or files will open.</p>`);

  const stage = content.querySelector('.heap-stage');
  const caption = content.querySelector('.heap-caption');
  const slider = content.querySelector('input');
  const list = content.querySelector('.lab-order ol');
  const buttons = list.querySelectorAll('button');
  const back = content.querySelector('[data-action="lab-back"]');
  const next = content.querySelector('[data-action="lab-next"]');
  const play = content.querySelector('[data-action="lab-play"]');
  let step = 0;
  let timer = null;

  function togglePlayback(running) {
    clearInterval(timer);
    timer = running ? setInterval(() => seek(step + 1), 1550) : null;
    play.innerHTML = running ? `${icon('pause', 'small')}Pause` : `${icon('play', 'small')}${step === total ? 'Replay' : 'Play'}`;
  }

  function seek(position) {
    const old = step;
    step = position;
    const frame = frames[step] || [];
    back.disabled = step === 0;
    next.disabled = step === total;
    slider.value = step;
    content.querySelector('.lab-counter').textContent = `${step} / ${total}`;
    content.querySelector('#lab-remaining').textContent = `${total - step} left${total - step > 7 ? ' · showing top 7' : ''}`;
    buttons[old]?.removeAttribute('aria-current');
    for (let i = Math.min(old, step); i < Math.max(old, step); i++) {
      buttons[i].classList.toggle('popped', i < step);
    }
    buttons[step]?.setAttribute('aria-current', 'step');
    const active = buttons[Math.min(step, total - 1)];
    const top = active.offsetTop;
    if (top < list.scrollTop || top + active.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = top - (list.clientHeight - active.offsetHeight) / 2;
    }
    renderHeap(stage, frame, resources);
    if (step === total) {
      caption.textContent = `All ${count(total, 'resource')} popped. The heap is empty.`;
      togglePlayback(false);
      return;
    }
    const root = items[step];
    const tied = root.priority === items[step + 1]?.priority;
    const reason = tied ? 'Equal priorities follow saved order.' : `Highest priority · ${root.priority}`;
    caption.innerHTML = `Next up <strong>${escapeHtml(root.name)}</strong><span>${reason}</span>`;
  }

  function jump(position) {
    seek(position);
    togglePlayback(false);
  }

  play.addEventListener('click', () => {
    if (step === total) seek(0);
    togglePlayback(!timer);
  });
  back.addEventListener('click', () => jump(step - 1));
  next.addEventListener('click', () => jump(step + 1));
  slider.addEventListener('input', () => jump(slider.valueAsNumber));
  list.addEventListener('click', event => {
    const button = event.target.closest('[data-step]');
    if (button) jump(Number(button.dataset.step));
  });
  seek(0);
  return () => clearInterval(timer);
}

function renderHeap(stage, frame, resources) {
  if (!frame.length) {
    stage.innerHTML = `<div class="heap-complete">${icon('status')}Replay complete</div>`;
    return;
  }
  const points = [[50, 15], [25, 48], [75, 48], [12.5, 81], [37.5, 81], [62.5, 81], [87.5, 81]];
  const edges = frame.slice(1).map((_, i) => {
    const [x1, y1] = points[Math.floor(i / 2)];
    const [x2, y2] = points[i + 1];
    return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" vector-effect="non-scaling-stroke"/>`;
  });
  const previous = new Map(Array.from(stage.querySelectorAll('.heap-node'), node => [node.dataset.position, node.getBoundingClientRect()]));
  stage.innerHTML = `<svg viewBox="0 0 100 100" preserveAspectRatio="none">${edges.join('')}</svg>`;
  frame.forEach((position, i) => {
    const item = resources[position];
    const node = document.createElement('div');
    node.className = 'heap-node';
    node.dataset.position = position;
    node.style.left = `${points[i][0]}%`;
    node.style.top = `${points[i][1]}%`;
    node.title = item.name;
    node.innerHTML = `<strong>${item.priority}</strong><span>${escapeHtml(item.name)}</span>`;
    stage.append(node);
    const from = previous.get(String(position));
    if (from && !reducedMotion.matches) {
      const to = node.getBoundingClientRect();
      node.animate([{ translate: `${from.left - to.left}px ${from.top - to.top}px` }, { translate: '0 0' }],
        { duration: 380, easing: 'cubic-bezier(.2,.8,.2,1)' });
    }
  });
}
