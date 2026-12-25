"use strict";

const find = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];

function setupDeck() {
  const form = find('#settings');
  if (!form) return;

  function setMedia() {
    const solo = form.elements.mode.value === 'solo';
    const name = form.elements.namedItem('name');
    name.disabled = solo;
    name.required = !solo;
    name.closest('[data-name]').hidden = solo;
    find('[data-start]').textContent = solo ? 'Начать подбор' : 'Создать комнату';
    const media = form.elements.media_type.value;
    all('[data-genre]').forEach(label => {
      label.hidden = label.dataset.genre !== media;
      label.querySelector('input').disabled = label.hidden;
    });
    find('#duration-label').textContent = media === 'tv' ? 'Серия до, мин' : 'Фильм до, мин';
  }
  form.addEventListener('change', setMedia);
  setMedia();
}

function landing() {
  const scenes = all('.scene');
  if (scenes.length > 1) find('.frames .switch').hidden = false;
  const marks = all('.track i');
  let active = 0;
  all('[data-scene]').forEach(button => button.onclick = () => {
    scenes[active].hidden = true;
    active = (active + Number(button.dataset.scene) + scenes.length) % scenes.length;
    const image = scenes[active].querySelector('img');
    if (image.dataset.src) {
      image.src = image.dataset.src;
      delete image.dataset.src;
    }
    scenes[active].hidden = false;
    marks.forEach((mark, i) => mark.classList.toggle('active', i === active));
  });
  const strip = find('.strip');
  if (!strip) return;
  function updateShelf() {
    const empty = !strip.querySelector('.tile:not([hidden])');
    find('.shelf .empty').hidden = !empty;
    find('.shelf .switch').hidden = empty || strip.scrollWidth <= strip.clientWidth + 1;
  }
  updateShelf();
  window.addEventListener('resize', updateShelf);
  all('[data-filter]').forEach(button => button.onclick = () => {
    all('[data-filter]').forEach(tab => {
      tab.setAttribute('aria-pressed', String(tab === button));
    });
    all('.tile').forEach(tile => tile.hidden = tile.dataset.kind !== button.dataset.filter);
    updateShelf();
    strip.scrollLeft = 0;
  });
  all('[data-shift]').forEach(button => button.onclick = () => {
    const max = strip.scrollWidth - strip.clientWidth;
    const forward = button.dataset.shift === '1';
    const gap = parseFloat(getComputedStyle(strip).columnGap);
    let left = strip.scrollLeft + Number(button.dataset.shift) * (strip.clientWidth + gap);
    if (forward && strip.scrollLeft >= max - 1) left = 0;
    if (!forward && strip.scrollLeft < 1) left = max;
    strip.scrollTo({
      left,
      behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
    });
  });
}

// One dialog for all shelves. The same links open a full page without JavaScript.
function movieDetails() {
  const dialog = find('#movie-details');
  if (!dialog?.showModal) return;
  const content = dialog.querySelector('[data-content]');
  let current;
  const resize = new ResizeObserver(() => {
    const short = content.querySelector('.synopsis.short');
    if (short) short.nextElementSibling.hidden = short.scrollHeight <= short.clientHeight + 1;
  });

  function setupDescription() {
    const plot = content.querySelector('.synopsis');
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'text-link more';
    toggle.hidden = true;
    plot.id = 'movie-plot';
    toggle.setAttribute('aria-controls', plot.id);
    function expand(open) {
      plot.classList.toggle('short', !open);
      toggle.setAttribute('aria-expanded', String(open));
      toggle.textContent = open ? 'Свернуть' : 'Читать полностью';
    }
    toggle.onclick = () => expand(plot.classList.contains('short'));
    plot.after(toggle);
    expand(false);
    resize.observe(plot);
  }

  dialog.onclick = event => {
    if (event.target === dialog) dialog.close();
  };
  dialog.onclose = () => {
    if (dialog.open) return;
    current?.abort();
    resize.disconnect();
    content.replaceChildren();
    dialog.removeAttribute('aria-labelledby');
  };
  // Open before Telegram checks the dialog state in its bubbling click handler.
  document.addEventListener('click', async event => {
    const link = event.target.closest('a[data-details]');
    if (!link || event.defaultPrevented || event.button || event.ctrlKey ||
        event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    current?.abort();
    const controller = new AbortController();
    current = controller;
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    status.textContent = 'Загружаем описание…';
    content.replaceChildren(status);
    dialog.showModal();
    const timer = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(link.href, {
        headers: {'X-Requested-With': 'XMLHttpRequest'},
        signal: controller.signal
      });
      if (!response.ok || response.redirected) throw new Error();
      const html = await response.text();
      if (!dialog.open || controller !== current) return;
      content.innerHTML = html;
      const title = content.querySelector('h2');
      title.id = 'movie-heading';
      dialog.setAttribute('aria-labelledby', title.id);
      content.querySelector('[name=back]').value = location.pathname + location.search;
      setupDescription();
      dialog.scrollTop = 0;
    } catch {
      if (!dialog.open || controller !== current) return;
      status.textContent = 'Не удалось загрузить описание.';
      const fallback = document.createElement('a');
      fallback.href = link.href;
      fallback.className = 'text-link';
      fallback.textContent = 'Открыть на отдельной странице';
      content.replaceChildren(status, fallback);
    } finally {
      clearTimeout(timer);
    }
  }, true);
}

function roomStatus() {
  for (const copy of all('[data-copy]')) {
    copy.onclick = async () => {
      const input = copy.previousElementSibling;
      try {
        await navigator.clipboard.writeText(input.value);
        copy.querySelector('span').textContent = 'Скопировано';
      } catch {
        input.select();
        copy.querySelector('span').textContent = 'Скопируйте ссылку';
      }
    };
  }
  for (const cancel of all('[data-cancel]')) {
    cancel.onclick = () => {
      const row = cancel.closest('details');
      row.open = false;
      row.querySelector('summary').focus();
    };
  }
  const room = find('[data-poll]');
  if (!room) return;
  const poll = async () => {
    if (!document.hidden && room.isConnected) {
      try {
        const response = await fetch(room.dataset.poll, {
          cache: 'no-store'
        });
        if (!room.isConnected) return;
        if (response.status === 404) return location.reload();
        if (response.ok) {
          const status = await response.json();
          if (!room.isConnected) return;
          if (status.revision !== room.dataset.revision) return location.reload();
          for (const count of room.querySelectorAll('[data-answers]')) {
            count.textContent = status.answers[count.dataset.answers];
          }
          const finished = room.querySelector('[data-finished]');
          if (finished) finished.textContent = status.finished;
        }
      } catch {
        // Retry after a temporary network outage.
      }
    }
    if (room.isConnected) setTimeout(poll, 3500);
  };
  setTimeout(poll, 3500);
}

function bindBallot() {
  const card = find('[data-swipe]');
  if (!card) return;
  const plot = card.querySelector('.plot');
  if (plot && matchMedia('(max-width: 640px), (max-height: 540px)').matches) {
    plot.open = false;
  }
  const form = card.querySelector('form');
  const vote = value => form.requestSubmit(form.querySelector('button[value="' + value + '"]'));
  let origin = null;
  card.onpointerdown = e => {
    if (e.target.closest('button, summary') || !e.isPrimary) return;
    origin = e.clientX;
    card.setPointerCapture(e.pointerId);
  };
  card.onpointermove = e => {
    if (origin === null || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const dx = Math.max(-120, Math.min(120, e.clientX - origin));
    card.style.transform = 'translateX(' + dx / 3 + 'px) rotate(' + dx / 25 + 'deg)';
  };
  card.onpointercancel = () => {
    origin = null;
    card.style.transform = '';
  };
  card.onpointerup = e => {
    if (origin === null) return;
    const dx = e.clientX - origin;
    card.onpointercancel();
    if (Math.abs(dx) > 68) vote(dx > 0 ? 2 : 0);
  };
  document.onkeydown = e => {
    const keys = {
      ArrowLeft: 0,
      ArrowDown: 1,
      ArrowRight: 2
    };
    if (e.repeat || find('.removal[open]') || !(e.key in keys) || !card.isConnected) return;
    e.preventDefault();
    vote(keys[e.key]);
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (form.dataset.busy) return;
    const data = new FormData(form);
    data.set('value', event.submitter.value);
    form.dataset.busy = 'true';
    try {
      const response = await fetch(form.action, {
        method: 'POST',
        body: data
      });
      if (!response.ok) throw new Error();
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      find('#main').replaceWith(page.querySelector('#main'));
      history.replaceState(null, '', response.url);
      document.onkeydown = null;
      bindBallot();
      roomStatus();
      landing();
      find('.voting')?.setAttribute('aria-live', 'polite');
      window.scrollTo(0, 0);
    } catch {
      location.reload();
    }
  };
}

function fallbackImage(img) {
  if (img.matches?.('.scene img')) img.hidden = true;
  if (!img.matches?.('.poster img')) return;
  const label = img.alt || img.closest('.tile')?.querySelector('b')?.textContent;
  img.replaceWith(document.createTextNode(label || 'Нет постера'));
}
document.addEventListener('error', event => fallbackImage(event.target), true);
all('img[src]').filter(img => img.complete && !img.naturalWidth).forEach(fallbackImage);
setupDeck();
movieDetails();
landing();
roomStatus();
bindBallot();

function tasteCharts() {
  const tabs = find('[data-charts]');
  if (!tabs) return;
  const buttons = [...tabs.querySelectorAll('button')];
  function select(button) {
    for (const tab of buttons) {
      const group = document.getElementById(tab.getAttribute('aria-controls'));
      group.hidden = tab !== button;
      group.querySelector('h2').classList.add('sr-only');
      tab.setAttribute('aria-pressed', String(tab === button));
    }
  }
  for (const button of buttons) button.onclick = () => select(button);
  select(buttons[0]);
  tabs.hidden = false;
}
tasteCharts();
