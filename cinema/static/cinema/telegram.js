"use strict";

(() => {
  const app = window.Telegram?.WebApp;
  if (!app) return;
  app.ready();
  if (!app.initData) return;
  app.expand();
  const launch = document.querySelector('#launch');
  if (launch) {
    document.querySelector('#launch-status').textContent = 'Открываем MovieSwipe…';
    launch.elements.init_data.value = app.initData;
    launch.requestSubmit();
    return;
  }

  const home = document.querySelector('.brand');
  if (app.isVersionAtLeast('6.1') && home) {
    const back = app.BackButton;
    if (home.pathname === location.pathname) {
      back.hide();
    } else {
      back.onClick(() => {
        const dialog = document.querySelector('dialog[open]');
        if (dialog) dialog.close();
        else location.assign(home.href);
      });
      back.show();
    }
  }
})();
