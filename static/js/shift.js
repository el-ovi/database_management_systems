/* Страница 2.3: локальный администратор. Комнаты и запросы бронирования. */
(async function () {
  'use strict';

  const el = CW.el;
  const instId = await CW.guardRole('локальный администратор');
  if (!instId) return;

  const content = document.getElementById('content');
  const roomsList = el('div', { class: 'hscroll' });
  const bookingsList = el('div', { class: 'hscroll' });
  let institution = null;
  const shown = { rooms: '', bookings: '' };

  function showError(err) {
    CW.openMessage('Не удалось выполнить действие', err.message);
  }

  // Заменяет содержимое списка, сохраняя положение прокрутки
  function fill(list, nodes) {
    const keep = list.scrollLeft;
    list.replaceChildren(...nodes);
    list.scrollLeft = keep;
  }

  // ---------- Окно ПодтвУб ----------
  function openCleaningConfirm(room) {
    const win = CW.openModal({ title: 'Подтвердить состояние комнаты' });
    win.body.append(el('p', { text: 'Комната №' + room.number + ' (' + room.name + ').' }));
    win.foot.append(el('div', { class: 'foot-row' },
      el('button', {
        class: 'btn', type: 'button', text: 'Комната готова к использованию',
        onclick: async () => {
          try {
            await CW.post('/api/room/ready', { room_id: room.room_id });
            win.close();
          } catch (err) {
            win.close();
            showError(err);
          }
          loadRooms(true);
        },
      }),
      el('button', { class: 'btn btn-light', type: 'button', text: 'Отмена', onclick: win.close })));
  }

  // ---------- Панель комнаты: нижний элемент зависит от состояния ----------
  function roomPanel(room) {
    let action;
    if (room.status === 'свободна') {
      action = el('button', {
        class: 'btn', type: 'button', text: 'Забронировать',
        onclick: () => CW.openBooking(
          { institution_id: instId, name: institution.name },
          { asStaff: true, roomId: room.room_id, onDone: () => loadBookings(true) }),
      });
    } else if (room.status === 'занята') {
      action = el('div', { class: 'state-box', text: 'В ПРОЦЕССЕ' });
    } else {
      action = el('button', { class: 'btn', type: 'button', text: 'Подтвердить уборку', onclick: () => openCleaningConfirm(room) });
    }
    return el('div', { class: 'panel hroom clickable', onclick: () => CW.openRoomDay(room) },
      el('div', { class: 'hroom-photo' }, CW.photo(room.photo)),
      el('div', { class: 'hroom-body' },
        el('div', { class: 'room-name', text: room.name }),
        el('div', { text: 'Вместимость: ' + room.capacity }),
        el('div', { text: 'Состояние: ' + CW.capitalize(room.status) }),
        el('div', { text: 'Номер комнаты: ' + room.number })),
      el('div', { class: 'hroom-action', onclick: (event) => event.stopPropagation() }, action));
  }

  async function loadRooms(force) {
    try {
      const data = await CW.get('/api/shift/rooms?institution_id=' + instId);
      const signature = JSON.stringify(data.rooms);
      if (!force && signature === shown.rooms) return;
      shown.rooms = signature;
      fill(roomsList, data.rooms.length
        ? data.rooms.map(roomPanel)
        : [el('div', { class: 'notice', text: 'В учреждении пока нет комнат.' })]);
    } catch (err) {
      if (err.status === 403) location.replace('/my.html');
    }
  }

  // ---------- Запросы бронирования ----------
  async function activate(item) {
    try {
      await CW.post('/api/booking/activate', { booking_id: item.booking_id });
    } catch (err) {
      showError(err);
    }
    loadBookings(true);
  }

  async function complete(item) {
    try {
      await CW.post('/api/booking/complete', { booking_id: item.booking_id });
    } catch (err) {
      showError(err);
    }
    loadBookings(true);
    loadRooms(true);
  }

  // Подтверждение отмены запроса брони: клиент с учётной записью получит уведомление
  function openCancel(item) {
    const win = CW.openModal({ title: 'Отмена запроса брони' });
    const error = el('div', { class: 'error-panel', hidden: true });
    win.body.append(
      el('p', { text: 'Отменить запрос брони комнаты №' + item.room_number + ' на ' + CW.fmtRange(item.start_time, item.end_time) + '?' }),
      el('p', { class: 'muted', text: item.client_id
        ? 'Клиент получит уведомление об отмене. Это время станет доступно для других броней.'
        : 'Это время станет доступно для других броней.' }));
    win.foot.append(error, el('div', { class: 'foot-row' },
      el('button', {
        class: 'btn', type: 'button', text: 'Да, отменить',
        onclick: async () => {
          try {
            await CW.post('/api/booking/cancel', { booking_id: item.booking_id });
            win.close();
            loadBookings(true);
          } catch (err) {
            error.textContent = err.message;
            error.hidden = false;
            loadBookings(true);
          }
        },
      }),
      el('button', { class: 'btn btn-light', type: 'button', text: 'Нет', onclick: win.close })));
  }

  function bookingPanel(item) {
    let action;
    if (item.status === 'создана') {
      action = item.awaiting
        ? el('button', { class: 'btn', type: 'button', text: 'Ожидание клиента...', disabled: true })
        : el('button', { class: 'btn', type: 'button', text: 'Активировать бронь', onclick: () => activate(item) });
    } else {
      action = el('button', { class: 'btn', type: 'button', text: 'Подтвердить бронь', onclick: () => complete(item) });
    }
    // Если у клиента нет учётной записи, вместо логина показываем контакты из заявки
    const who = item.login || ('Без учётной записи: ' + (item.contact_name || item.contact_phone));
    return el('div', { class: 'panel hbook' },
      el('div', { class: 'room-name', text: who }),
      el('div', { text: 'Номер комнаты: ' + item.room_number }),
      el('div', { text: 'Стоимость: ' + CW.fmtMoney(item.total_price) }),
      el('div', { text: CW.fmtRange(item.start_time, item.end_time) }),
      el('div', { class: 'status-tag', text: 'Статус: ' + item.status }),
      el('div', { class: 'hroom-action' }, action,
        el('button', { class: 'btn btn-light', type: 'button', text: 'Отменить запрос', onclick: () => openCancel(item) })));
  }

  async function loadBookings(force) {
    try {
      const data = await CW.get('/api/shift/bookings?institution_id=' + instId);
      const signature = JSON.stringify(data.bookings);
      if (!force && signature === shown.bookings) return;
      shown.bookings = signature;
      fill(bookingsList, data.bookings.length
        ? data.bookings.map(bookingPanel)
        : [el('div', { class: 'notice', text: 'Запросов на бронь пока нет.' })]);
    } catch (err) {
      if (err.status === 403) location.replace('/my.html');
    }
  }

  try {
    institution = await CW.get('/api/institution?id=' + instId);
  } catch (err) {
    content.append(el('div', { class: 'error-panel', text: err.message }));
    return;
  }
  document.title = 'Смена - ' + institution.name;

  content.append(
    el('h1', { class: 'title', text: 'Комнаты' }),
    roomsList,
    el('h1', { class: 'title', style: 'margin-top:28px', text: 'Запросы бронирования' }),
    bookingsList);

  loadRooms(true);
  loadBookings(true);
  // Окно комнаты сообщает, что бронь окончена: обновляем списки сразу, не дожидаясь таймера
  document.addEventListener('cw:rooms-changed', () => { loadRooms(true); loadBookings(true); });
  // Состояния меняются и без действий администратора (ответ клиента, конец брони), поэтому обновляем списки
  setInterval(() => { loadRooms(false); loadBookings(false); }, 5000);
})();
