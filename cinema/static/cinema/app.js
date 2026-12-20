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
    find('#duration-label').textContent = media === 'tv' ? 'Первая серия, мин' : 'Фильм, мин';
  }
  form.addEventListener('change', setMedia);
  setMedia();
}

function landing() {
  const scenes = all('.scene');
  let active = 0;
  all('[data-scene]').forEach(button => button.onclick = () => {
    scenes[active].hidden = true;
    active = (active + Number(button.dataset.scene) + scenes.length) % scenes.length;
    scenes[active].hidden = false;
  });
  const strip = find('.strip');
  function updateShelf() {
    const empty = !strip.querySelector('.tile:not([hidden])');
    find('.shelf .empty').hidden = !empty;
    all('[data-shift]').forEach(button => button.disabled = empty);
  }
  if (strip) updateShelf();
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
  all('[data-details]').forEach(button => button.onclick = () => {
    const dialog = document.getElementById(button.dataset.details);
    const tile = dialog.closest('.tile');
    // A featured movie can be opened while the TV tab is active.
    if (tile.hidden) {
      tile.hidden = false;
      dialog.addEventListener('close', () => { tile.hidden = true; }, {once: true});
    }
    dialog.showModal();
  });
  all('dialog').forEach(dialog => dialog.onclick = event => {
    if (event.target === dialog) dialog.close();
  });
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

document.addEventListener('error', event => {
  const img = event.target;
  if (img.matches?.('.poster img')) img.replaceWith(document.createTextNode(img.alt));
}, true);
setupDeck();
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
