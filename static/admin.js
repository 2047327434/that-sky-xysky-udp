'use strict';
(function () {
  var toggle = document.querySelector('.mobile-menu-toggle');
  var sidebar = document.querySelector('#sidebar-nav');
  var backdrop = document.querySelector('.mobile-menu-backdrop');
  var close = document.querySelector('.sidebar__close');
  if (!toggle || !sidebar || !backdrop) return;
  function closeMenu() {
    document.body.classList.remove('menu-open');
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-label', '打开菜单');
    sidebar.setAttribute('aria-hidden', 'true');
  }
  function openMenu() {
    document.body.classList.add('menu-open');
    toggle.setAttribute('aria-expanded', 'true');
    toggle.setAttribute('aria-label', '关闭菜单');
    sidebar.setAttribute('aria-hidden', 'false');
  }
  toggle.addEventListener('click', function () { document.body.classList.contains('menu-open') ? closeMenu() : openMenu(); });
  backdrop.addEventListener('click', closeMenu);
  if (close) close.addEventListener('click', closeMenu);
  sidebar.querySelectorAll('a').forEach(function (link) { link.addEventListener('click', closeMenu); });
  document.addEventListener('keydown', function (event) { if (event.key === 'Escape') closeMenu(); });
  window.addEventListener('resize', function () { if (window.innerWidth > 760) closeMenu(); });
  if (window.innerWidth <= 760) sidebar.setAttribute('aria-hidden', 'true');
}());

(function () {
  var form = document.querySelector('[data-social-bulk]');
  if (!form) return;
  var selectAll = form.querySelector('[data-social-select-all]');
  var items = Array.prototype.slice.call(form.querySelectorAll('[data-social-select-item]'));
  var countLabel = form.querySelector('[data-social-selected-count]');
  var bulkButtons = Array.prototype.slice.call(form.querySelectorAll('.queue-toolbar button[type="submit"]'));
  function sync() {
    var selected = items.filter(function (item) { return item.checked; }).length;
    if (selectAll) {
      selectAll.checked = items.length > 0 && selected === items.length;
      selectAll.indeterminate = selected > 0 && selected < items.length;
    }
    if (countLabel) countLabel.textContent = '已选 ' + selected + ' 条';
    bulkButtons.forEach(function (button) { button.disabled = selected === 0; });
  }
  if (selectAll) selectAll.addEventListener('change', function () {
    items.forEach(function (item) { item.checked = selectAll.checked; });
    sync();
  });
  items.forEach(function (item) { item.addEventListener('change', sync); });
  sync();
}());
