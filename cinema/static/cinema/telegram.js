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
    // Request fullscreen once, after the login form navigates to the app.
    try { sessionStorage.setItem('mini-launch', '1'); } catch {}
    launch.submit();
    setTimeout(() => {
      status.textContent = 'Вход занимает больше времени, чем обычно. Проверьте соединение или откройте сайт напрямую.';
    }, 10000);
  }

  function desktopScreen(app) {
    const button = document.querySelector('#screen-mode');
    const desktop = ['tdesktop', 'macos', 'unigram', 'web', 'weba', 'webk'];
    if (!button || !desktop.includes(app.platform)) return;
    const label = button.querySelector('span');
    const icon = button.querySelector('use');
    button.hidden = false;

    function browserMode() {
      label.textContent = 'Браузер';
      button.title = 'Открыть сайт в браузере';
      icon.setAttribute('href', '#expand-icon');
      button.onclick = () => app.openLink(document.querySelector('.brand').href);
    }
    function update() {
      label.textContent = app.isFullscreen ? 'В окне' : 'Экран';
      button.title = app.isFullscreen ? 'Выйти из полноэкранного режима' : 'На весь экран';
      icon.setAttribute('href', app.isFullscreen ? '#shrink-icon' : '#expand-icon');
    }
    function toggle() {
      try {
        if (app.isFullscreen) app.exitFullscreen();
        else app.requestFullscreen();
      } catch {
        browserMode();
      }
    }
    if (!app.isVersionAtLeast('8.0') || !app.requestFullscreen) return browserMode();
    button.onclick = toggle;
    app.onEvent('fullscreenChanged', update);
    app.onEvent('fullscreenFailed', event => {
      if (event.error === 'UNSUPPORTED') browserMode();
    });
    update();
    try {
      if (sessionStorage.getItem('mini-launch')) {
        sessionStorage.removeItem('mini-launch');
        if (!app.isFullscreen) toggle();
      }
    } catch {}
  }

  function connect() {
    const app = window.Telegram?.WebApp;
    if (!app) return;
    app.ready();
    if (!app.initData && !document.body.classList.contains('mini')) return;
    app.expand();
    if (app.isVersionAtLeast('6.9')) {
      app.setHeaderColor('#111418');
      app.setBackgroundColor('#111418');
    }
    if (launch) {
      if (app.initData) submit(app.initData);
      return;
    }
    desktopScreen(app);
    const home = document.querySelector('.brand');
    if (!app.isVersionAtLeast('6.1') || !home) return;
    const back = app.BackButton;
    const onHome = home.hasAttribute('aria-current');
    function syncBack() {
      if (!onHome || document.querySelector('dialog[open]')) back.show();
      else back.hide();
    }
    back.onClick(() => {
      const dialog = document.querySelector('dialog[open]');
      if (dialog) dialog.close();
      else if (!onHome) location.assign(home.href);
    });
    document.addEventListener('click', event => {
      if (event.target.closest('[data-details]')) syncBack();
    });
    document.addEventListener('close', syncBack, true);
    syncBack();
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
