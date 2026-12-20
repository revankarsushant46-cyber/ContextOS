'use strict';

// Each frame is the top of the helper's heap just before a pop.
// Positions refer to the original saved order, including when priorities tie.
function showRestoreLab(project) {
  const selected = selection(project).selected;
  dialog.dataset.mode = 'lab';
  const form = openDialog('Restore lab', `
    <label class="field lab-picker">Snapshot
      <select id="lab-snapshot">${snapshotOptions(project, selected)}</select>
    </label>
    <div id="lab-content"></div>`);
  const picker = form.querySelector('#lab-snapshot');
  focusThemedSelect(picker);
  const content = form.querySelector('#lab-content');
  let request = 0;
  let stopPlayback;

  async function load() {
    stopPlayback?.();
    const version = ++request;
    const at = picker.value;
    const current = () => version === request && dialog.open && form.isConnected;
    content.innerHTML = '<p role="status">Looking up the snapshot…</p>';
    try {
      const trace = await api('restore-trace', { workspace: project.id, at });
      if (!current()) return;
      content.innerHTML = lookupPath(trace.path, project.snapshots);
      if (!trace.frames.length) {
        content.insertAdjacentHTML('beforeend', '<p role="status">This snapshot is empty. Choose another snapshot to trace its restore order.</p>');
        return;
      }
      stopPlayback = mountHeapReplay(content, trace);
    } catch (error) {
      if (!current()) return;
      content.innerHTML = `<p role="alert">${escapeHtml(error.message)}</p>${action('retry-trace', 'Retry', 'redo')}`;
      content.querySelector('button').addEventListener('click', load);
    }
  }

  picker.addEventListener('change', load);
  dialog.addEventListener('close', () => stopPlayback?.(), { once: true });
  load();
}

function lookupPath(path, snapshots) {
  const names = new Map(snapshots.map(saved => [saved.at, saved.name]));
  const steps = path.map((at, i) => {
    const next = path[i + 1];
    const direction = next < at ? 'Earlier · left' : 'Later · right';
    return `<li><span class="lookup-node" title="${escapeHtml(at)}">
      <strong>${escapeHtml(names.get(at) || localDate(at))}</strong>
      <time datetime="${escapeHtml(at)}">${escapeHtml(timelineDate.format(new Date(at)))} · ${escapeHtml(sessionClock.format(new Date(at)))}</time></span>
      ${next ? `<span class="lookup-direction">${direction} ${icon('arrow', 'small')}</span>` : icon('status', 'small')}</li>`;
  });
  return `<details class="lab-path" open><summary>${icon('tree', 'small')}AVL lookup
    <span>${count(path.length, 'node')} visited</span>${icon('chevron', 'small')}</summary>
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
