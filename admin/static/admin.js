'use strict';

const menuToggle = document.querySelector('.mobile-menu-toggle');
const sidebar = document.querySelector('#sidebar-nav');
const backdrop = document.querySelector('.mobile-menu-backdrop');
const closeButton = document.querySelector('.sidebar__close');

if (menuToggle && sidebar && backdrop) {
  const closeMenu = () => {
    document.body.classList.remove('menu-open');
    menuToggle.setAttribute('aria-expanded', 'false');
    menuToggle.setAttribute('aria-label', '打开菜单');
    sidebar.setAttribute('aria-hidden', 'true');
  };
  const openMenu = () => {
    document.body.classList.add('menu-open');
    menuToggle.setAttribute('aria-expanded', 'true');
    menuToggle.setAttribute('aria-label', '关闭菜单');
    sidebar.setAttribute('aria-hidden', 'false');
    if (closeButton) closeButton.focus();
  };

  menuToggle.addEventListener('click', () => {
    if (menuToggle.getAttribute('aria-expanded') === 'true') closeMenu();
    else openMenu();
  });
  if (closeButton) closeButton.addEventListener('click', () => {
    closeMenu();
    menuToggle.focus();
  });
  backdrop.addEventListener('click', closeMenu);
  sidebar.querySelectorAll('a').forEach(link => link.addEventListener('click', closeMenu));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && document.body.classList.contains('menu-open')) {
      closeMenu();
      menuToggle.focus();
    }
  });

  const desktop = window.matchMedia('(min-width: 901px)');
  const syncViewport = () => {
    if (desktop.matches) {
      document.body.classList.remove('menu-open');
      menuToggle.setAttribute('aria-expanded', 'false');
      sidebar.removeAttribute('aria-hidden');
    } else {
      sidebar.setAttribute('aria-hidden', 'true');
    }
  };
  syncViewport();
  desktop.addEventListener('change', syncViewport);
}
