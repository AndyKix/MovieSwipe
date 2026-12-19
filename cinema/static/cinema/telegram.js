"use strict";

(() => {
  const launch = document.querySelector('#launch');
  const status = document.querySelector('#launch-status');
  const sdk = document.querySelector('#telegram-sdk');
  const fragment = new URLSearchParams(location.hash.slice(1));
  let submitted = false;

  function submit(raw) {
    if (!launch || submitted || !raw) return;
    submitted = true;
    status.textContent = 'Открываем MovieSwipe…';
    launch.elements.init_data.value = raw;
    // Use native submission even on Android WebViews without requestSubmit.
    launch.submit();
    setTimeout(() => {
      status.textContent = 'Вход занимает больше времени, чем обычно. Проверьте соединение или откройте сайт напрямую.';
    }, 10000);
  }

  function connect() {
    const app = window.Telegram?.WebApp;
    if (!app) return;
    app.ready();
    if (!app.initData) return;
    app.expand();
    if (launch) {
      submit(app.initData);
      return;
    }
    const home = document.querySelector('.brand');
    if (!app.isVersionAtLeast('6.1') || !home) return;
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

  function fallback() {
    if (submitted) return;
    // Android can provide the signed payload before the remote SDK is available.
    try {
      window.TelegramWebviewProxy?.postEvent('web_app_ready', '{}');
    } catch {
      // The ordinary browser link is still available.
    }
    if (!launch) return;
    const raw = fragment.get('tgWebAppData');
    if (raw) submit(raw);
    else status.textContent = 'Откройте приложение заново в Telegram или продолжите на сайте';
  }

  if (window.Telegram?.WebApp) connect();
  else sdk?.addEventListener('load', connect, {once: true});
  if (!submitted && launch) {
    sdk?.addEventListener('error', fallback, {once: true});
    setTimeout(fallback, 1800);
  }
})();
