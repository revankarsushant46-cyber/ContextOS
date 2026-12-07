'use strict';

// Keep the native select as the form value. Its button and popover share the app palette.
const selectMenus = new WeakMap();
let openSelectMenu;
let selectSequence = 0;

function enhanceSelects(root) {
  if (!('showPopover' in HTMLElement.prototype)) return;
  for (const select of root.querySelectorAll('select:not([multiple])')) {
    if (select.size <= 1 && !selectMenus.has(select)) enhanceSelect(select);
  }
}

function syncThemedSelect(select) {
  selectMenus.get(select)?.sync();
}

function focusThemedSelect(select) {
  (selectMenus.get(select)?.button || select)?.focus({ preventScroll: true });
}

function moveOptionHighlight(menu, option) {
  const highlight = menu.firstElementChild;
  highlight.classList.toggle('gliding', Boolean(option) && highlight.classList.contains('visible'));
  if (option) {
    highlight.style.setProperty('--highlight-top', `${option.offsetTop}px`);
    highlight.style.setProperty('--highlight-height', `${option.offsetHeight}px`);
  }
  highlight.classList.toggle('visible', Boolean(option));
}

function enhanceSelect(select) {
  const id = `contextos-select-${++selectSequence}`;
  const field = select.closest('label');
  const fieldName = field && Array.from(field.childNodes)
    .filter(node => node.nodeType === Node.TEXT_NODE || node instanceof HTMLSpanElement)
    .map(node => node.textContent.trim()).find(Boolean);
  const label = select.getAttribute('aria-label') || fieldName || 'Choose an option';
  const wrapper = document.createElement('span');
  wrapper.className = 'themed-select';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'select-trigger';
  button.setAttribute('role', 'combobox');
  button.setAttribute('aria-haspopup', 'listbox');
  button.setAttribute('aria-controls', id);
  button.setAttribute('aria-expanded', 'false');
  button.autofocus = select.autofocus;
  select.autofocus = false;
  const value = document.createElement('span');
  value.className = 'select-value';
  const arrow = document.createElement('span');
  arrow.className = 'select-arrow';
  arrow.setAttribute('aria-hidden', 'true');
  button.append(value, arrow);
  const menu = document.createElement('span');
  menu.id = id;
  menu.className = 'select-menu';
  menu.setAttribute('popover', 'manual');
  menu.setAttribute('role', 'listbox');
  menu.setAttribute('aria-label', label);
  const highlight = document.createElement('span');
  highlight.className = 'menu-highlight';
  highlight.setAttribute('aria-hidden', 'true');
  menu.append(highlight);
  select.before(wrapper);
  wrapper.append(button, select, menu);
  select.classList.add('themed-select-native');
  select.tabIndex = -1;
  select.setAttribute('aria-hidden', 'true');

  let active = -1;
  let trackingPointer = false;
  let letters = '';
  let lastKey = 0;
  const options = () => Array.from(select.options);
  const enabled = () => options().map((option, index) => option.disabled || option.hidden ? -1 : index).filter(index => index >= 0);

  function setActive(index, scroll = true) {
    menu.querySelector('.active')?.classList.remove('active');
    active = index;
    const option = menu.querySelector(`[data-option="${index}"]`);
    if (option) {
      option.classList.add('active');
      button.setAttribute('aria-activedescendant', option.id);
      if (scroll) {
        trackingPointer = false;
        moveOptionHighlight(menu, option);
        option.scrollIntoView({ block: 'nearest' });
      }
    } else button.removeAttribute('aria-activedescendant');
  }

  function sync() {
    const selectedOption = select.selectedOptions[0];
    const selected = selectedOption?.label || 'Choose an option';
    value.textContent = selectedOption?.dataset.displayLabel || selected;
    button.setAttribute('aria-label', `${label}, ${selected}`);
    button.setAttribute('aria-required', String(select.required));
    button.disabled = select.disabled;
    if (api === openSelectMenu) {
      const nodes = options().flatMap((option, index) => {
        if (option.hidden) return [];
        const row = document.createElement('span');
        row.id = `${id}-${index}`;
        row.className = 'select-option';
        row.dataset.option = index;
        row.setAttribute('role', 'option');
        row.setAttribute('aria-selected', String(option.selected));
        if (option.disabled) row.setAttribute('aria-disabled', 'true');
        const text = document.createElement('span');
        text.textContent = option.label;
        row.append(text);
        return row;
      });
      menu.replaceChildren(highlight, ...nodes);
      setActive(enabled().includes(active) ? active : select.selectedIndex, false);
      position();
    }
  }

  function position() {
    if (!button.isConnected || !menu.matches(':popover-open')) return;
    const rect = button.getBoundingClientRect();
    const below = window.innerHeight - rect.bottom - 12;
    const above = rect.top - 12;
    const flip = below < 155 && above > below;
    menu.style.width = `${Math.min(rect.width, window.innerWidth - 16)}px`;
    menu.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - rect.width - 8))}px`;
    menu.style.maxHeight = `${Math.max(80, Math.min(300, flip ? above : below))}px`;
    menu.style.top = `${flip ? Math.max(8, rect.top - menu.offsetHeight - 6) : rect.bottom + 6}px`;
  }

  function close() {
    if (menu.matches(':popover-open')) menu.hidePopover();
    button.setAttribute('aria-expanded', 'false');
    button.removeAttribute('aria-activedescendant');
    moveOptionHighlight(menu, null);
    if (openSelectMenu === api) openSelectMenu = undefined;
  }

  function open() {
    if (button.disabled || !enabled().length || openSelectMenu === api) return;
    openSelectMenu?.close();
    openSelectMenu = api;
    letters = '';
    active = enabled().includes(select.selectedIndex) ? select.selectedIndex : enabled()[0];
    trackingPointer = false;
    menu.showPopover();
    button.setAttribute('aria-expanded', 'true');
    sync();
    menu.querySelector('.active')?.scrollIntoView({ block: 'nearest' });
  }

  function choose(index) {
    if (!enabled().includes(index)) return;
    const changed = index !== select.selectedIndex;
    select.selectedIndex = index;
    close();
    sync();
    if (changed) {
      select.dispatchEvent(new Event('input', { bubbles: true }));
      select.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  button.addEventListener('click', () => openSelectMenu === api ? close() : open());
  button.addEventListener('blur', close);
  button.addEventListener('keydown', event => {
    const { key } = event;
    const isOpen = openSelectMenu === api;
    if (key === 'Escape' && isOpen) {
      event.preventDefault();
      event.stopPropagation();
      close();
    } else if (key === 'Tab' && isOpen) {
      choose(active);
    } else if (key === ' ' || key === 'Enter') {
      event.preventDefault();
      if (isOpen) choose(active);
      else open();
    } else if (['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(key)) {
      event.preventDefault();
      open();
      const indices = enabled();
      if (key === 'Home') setActive(indices[0]);
      else if (key === 'End') setActive(indices.at(-1));
      else if (isOpen || key === 'ArrowUp') setActive(indices[Math.max(0, Math.min(indices.length - 1,
        indices.indexOf(active) + (key === 'ArrowDown' ? 1 : -1)))]);
    } else if (key.length === 1 && !event.ctrlKey && !event.altKey && !event.metaKey) {
      event.preventDefault();
      open();
      const now = performance.now();
      letters = (now - lastKey > 550 ? '' : letters) + key.toLowerCase();
      lastKey = now;
      const repeated = Array.from(letters).every(letter => letter === letters[0]);
      const wanted = repeated ? letters[0] : letters;
      const indices = enabled();
      const matching = indices.filter(index => options()[index].label.toLowerCase().startsWith(wanted));
      const next = repeated ? matching.find(index => index > active) ?? matching[0] : matching[0];
      if (next !== undefined) setActive(next);
    }
  });
  menu.addEventListener('mousedown', event => {
    if (event.target.closest('[data-option]')) event.preventDefault();
  });
  menu.addEventListener('pointerover', event => {
    if (event.pointerType === 'touch') return;
    const row = event.target.closest('[data-option]');
    if (!row) return;
    trackingPointer = true;
    moveOptionHighlight(menu, row.matches('[aria-disabled="true"]') ? null : row);
  });
  menu.addEventListener('pointerleave', () => {
    if (trackingPointer) moveOptionHighlight(menu, null);
    trackingPointer = false;
  });
  menu.addEventListener('click', event => {
    const item = event.target.closest('[data-option]');
    if (item) {
      event.preventDefault();
      choose(Number(item.dataset.option));
    }
  });
  select.addEventListener('change', sync);
  const api = { wrapper, button, position, close, sync };
  selectMenus.set(select, api);
  new MutationObserver(sync).observe(select, { childList: true, subtree: true, attributes: true });
  sync();
}

document.addEventListener('pointerdown', event => {
  if (openSelectMenu && !openSelectMenu.wrapper.contains(event.target)) openSelectMenu.close();
}, true);
window.addEventListener('resize', () => openSelectMenu?.position());
window.addEventListener('scroll', () => openSelectMenu?.position(), true);
