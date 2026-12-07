'use strict';

function updateTheme(theme) {
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]').content = theme === 'dark' ? '#050505' : '#f8fafc';
}

function savedTheme() {
  const value = localStorage.getItem('contextos-theme');
  return ['light', 'dark'].includes(value) ? value : undefined;
}

updateTheme(savedTheme() ?? 'dark');
window.addEventListener('storage', event => {
  if (event.key === 'contextos-theme') updateTheme(savedTheme() ?? 'dark');
});
