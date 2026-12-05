/* Страница 2.4: клининг. Номера комнат, которые нужно убрать. */
(async function () {
  'use strict';

  const el = CW.el;
  const instId = await CW.guardRole('клининг');
  if (!instId) return;

  const content = document.getElementById('content');
  const list = el('div', { class: 'hscroll' });
  let shown = '';

  async function load() {
    try {
      const data = await CW.get('/api/cleaning?institution_id=' + instId);
      const signature = JSON.stringify(data.rooms);
      if (signature === shown) return;
      shown = signature;
      const keep = list.scrollLeft;
      list.replaceChildren(...(data.rooms.length
        ? data.rooms.map((room) => el('div', { class: 'panel clean-tile', text: String(room.number) }))
        : [el('div', { class: 'notice', text: 'Сейчас нет комнат, ожидающих уборки.' })]));
      list.scrollLeft = keep;
    } catch (err) {
      if (err.status === 403) location.replace('/my.html');
    }
  }

  content.append(el('h1', { class: 'title', text: 'Запросы на уборку' }), list);
  load();
  setInterval(load, 5000);
})();
