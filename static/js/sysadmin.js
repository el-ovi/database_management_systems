/* Страница 2.2: системный администратор. Комнаты и тарифы. */
(async function () {
  'use strict';

  const el = CW.el;
  const instId = await CW.guardRole('системный администратор');
  if (!instId) return;

  const content = document.getElementById('content');
  const list = el('div', { class: 'hscroll' });

  // ---------- Панель комнаты ----------
  function roomPanel(room) {
    const rows = room.tariffs.length
      ? room.tariffs.map((t) => el('tr', {}, el('td', { text: t.name }), el('td', { text: CW.fmtPrice(t.price_per_hour) })))
      : [el('tr', {}, el('td', { class: 'muted', text: 'Тарифы не заданы' }))];
    const remove = el('button', {
      class: 'corner-btn',
      type: 'button',
      title: 'Удалить комнату',
      'aria-label': 'Удалить комнату',
      text: '×',
      onclick: (event) => {
        event.stopPropagation();
        openDelete(room);
      },
    });
    return el('div', { class: 'panel hroom clickable', onclick: () => openRoomForm(room) },
      el('div', { class: 'hroom-photo' }, CW.photo(room.photo)),
      remove,
      el('div', { class: 'hroom-body' },
        el('div', { class: 'room-name', text: room.name }),
        el('div', { text: 'Вместимость: ' + room.capacity }),
        el('table', { class: 'mini-table' }, rows)));
  }

  async function load() {
    const keep = list.scrollLeft;
    try {
      const data = await CW.get('/api/rooms?institution_id=' + instId);
      const rooms = data.rooms.slice().sort((a, b) => a.number - b.number);
      list.replaceChildren(
        ...rooms.map(roomPanel),
        // Пустая панель с плюсом в самом конце списка: добавление комнаты
        el('button', { class: 'panel hroom add-room', type: 'button', 'aria-label': 'Добавить комнату', text: '+', onclick: () => openRoomForm(null) }));
      list.scrollLeft = keep;
    } catch (err) {
      list.replaceChildren(el('div', { class: 'error-panel', text: err.message }));
    }
  }

  // ---------- Удаление комнаты ----------
  function openDelete(room) {
    const win = CW.openModal({ title: 'Удаление комнаты' });
    const error = el('div', { class: 'error-panel', hidden: true });
    win.body.append(
      el('p', { text: 'Удалить комнату «' + room.name + '»?' }),
      el('p', { class: 'muted', text: 'Тарифы комнаты будут удалены. Если у комнаты есть история броней, она сохранится '
        + 'для отчётности, но забронировать такую комнату будет нельзя.' }));
    win.foot.append(error, el('div', { class: 'foot-row' },
      el('button', {
        class: 'btn', type: 'button', text: 'Да',
        onclick: async () => {
          try {
            await CW.post('/api/room/delete', { room_id: room.room_id });
            win.close();
            load();
          } catch (err) {
            error.textContent = err.message;
            error.hidden = false;
          }
        },
      }),
      el('button', { class: 'btn btn-light', type: 'button', text: 'Нет', onclick: win.close })));
  }

  // ---------- Окно КомРед ----------
  function openRoomForm(room) {
    const win = CW.openModal({ title: room ? 'Редактирование комнаты' : 'Новая комната' });
    const picker = CW.imagePicker(room ? room.photo : null, refresh);
    const number = el('input', { type: 'text', inputmode: 'numeric', maxlength: 4, placeholder: 'Например, 1', autocomplete: 'off' });
    const name = el('input', { type: 'text', maxlength: 100 });
    const capacity = el('input', { type: 'number', min: 1, max: 10000, step: 1 });
    const body = el('tbody');
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: 'Подтвердить' });

    if (room) {
      number.value = room.number;
      name.value = room.name;
      capacity.value = room.capacity;
    }

    const rowEmpty = (tr) => tr.querySelectorAll('input')[0].value.trim() === ''
      && tr.querySelectorAll('input')[1].value.trim() === '';

    function addRow(tariff) {
      const nameInput = el('input', { type: 'text', maxlength: 100, 'aria-label': 'Название тарифа' });
      const priceInput = el('input', { type: 'text', inputmode: 'decimal', maxlength: 12, 'aria-label': 'Цена в час' });
      if (tariff) {
        nameInput.value = tariff.name;
        priceInput.value = String(tariff.price_per_hour);
      }
      const tr = el('tr', { 'data-id': tariff ? tariff.tariff_id : '' },
        el('td', {}, nameInput), el('td', {}, priceInput));
      for (const input of [nameInput, priceInput]) input.addEventListener('input', onRowInput);
      body.append(tr);
    }

    // Внизу таблицы всегда ровно одна пустая строка: заполнили последнюю - появилась новая,
    // остались две пустые - лишняя убирается
    function normalize() {
      let rows = [...body.children];
      while (rows.length > 1 && rowEmpty(rows[rows.length - 1]) && rowEmpty(rows[rows.length - 2])) {
        rows[rows.length - 1].remove();
        rows = [...body.children];
      }
      if (rows.length === 0 || !rowEmpty(rows[rows.length - 1])) addRow(null);
    }
    function onRowInput() {
      normalize();
      refresh();
    }

    function tariffRows() {
      return [...body.children].filter((tr) => !rowEmpty(tr)).map((tr) => {
        const inputs = tr.querySelectorAll('input');
        return { tariff_id: tr.dataset.id ? Number(tr.dataset.id) : null, name: inputs[0].value, price_per_hour: inputs[1].value };
      });
    }

    if (room) room.tariffs.forEach(addRow);
    normalize();

    const field = (label, ...nodes) => el('div', { class: 'field' }, el('label', { text: label }), ...nodes);
    win.body.append(
      field('Изображение комнаты', picker.el),
      field('Номер комнаты в учреждении', number),
      field('Название комнаты', name),
      field('Вместимость', capacity),
      el('div', { class: 'field' },
        el('label', { text: 'Тарифы' }),
        el('table', { class: 'tariff-table' },
          el('thead', {}, el('tr', {}, el('th', { text: 'Название тарифа' }), el('th', { text: 'Цена в час, руб.' }))),
          body)));
    win.foot.append(error, submit);

    // При изменении существующей комнаты кнопка активна, только если что-то поменялось
    const snapshot = () => JSON.stringify([number.value.trim(), name.value, capacity.value, tariffRows(), picker.hasNew()]);
    const initial = snapshot();
    function refresh() { if (room) submit.disabled = snapshot() === initial; }
    number.addEventListener('input', refresh);
    name.addEventListener('input', refresh);
    capacity.addEventListener('input', refresh);
    refresh();

    submit.addEventListener('click', async () => {
      error.hidden = true;
      if (!(/^[0-9]{1,4}$/.test(number.value.trim()) && Number(number.value) >= 1)) {
        error.textContent = 'Укажите номер комнаты: целое число';
        error.hidden = false;
        return;
      }
      if (!name.value.trim() || !capacity.value) {
        error.textContent = 'Заполните название и вместимость комнаты';
        error.hidden = false;
        return;
      }
      submit.disabled = true;
      try {
        const photo = await picker.upload({ entity: 'room', institution_id: instId, room_id: room ? room.room_id : null });
        await CW.post('/api/room/save', {
          room_id: room ? room.room_id : null,
          institution_id: instId,
          number: number.value.trim(),
          name: name.value,
          capacity: Number(capacity.value),
          photo,
          tariffs: tariffRows(),
        });
        win.close();
        load();
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
        submit.disabled = false;
      }
    });
    number.focus();
  }

  content.append(
    el('h1', { class: 'title', text: 'Комнаты и тарифы' }),
    list);
  load();
})();
