/* Страница «Мои брони»: брони пользователя, которые ещё не закончились. */
(async function () {
  'use strict';

  const el = CW.el;
  await CW.start();

  const content = document.getElementById('content');
  if (!CW.user) {
    CW.needLogin(content);
    return;
  }

  const list = el('div', { class: 'hscroll' });
  let shown = '';

  // Подтверждение отмены: после неё время освобождается для других клиентов
  function openCancel(item) {
    const win = CW.openModal({ title: 'Отмена брони' });
    const error = el('div', { class: 'error-panel', hidden: true });
    win.body.append(
      el('p', { text: 'Отменить бронь в «' + item.institution_name + '»?' }),
      el('p', { class: 'muted', text: item.room_name + ' №' + item.room_number + ', ' + CW.fmtRange(item.start_time, item.end_time)
        + '. Это время станет доступно для других клиентов.' }));
    win.foot.append(error, el('div', { class: 'foot-row' },
      el('button', {
        class: 'btn', type: 'button', text: 'Да, отменить',
        onclick: async () => {
          try {
            await CW.post('/api/my/bookings/cancel', { booking_id: item.booking_id });
            win.close();
            load(true);
          } catch (err) {
            error.textContent = err.message;
            error.hidden = false;
            load(true);
          }
        },
      }),
      el('button', { class: 'btn btn-light', type: 'button', text: 'Нет', onclick: win.close })));
  }

  function card(item) {
    // Отменить можно только бронь, которая ещё не идёт: «создана» или «активна»
    const cancellable = item.status === 'создана' || item.status === 'активна';
    return el('div', { class: 'panel hbook-card' },
      el('div', { class: 'hroom-photo' }, CW.photo(item.photo)),
      el('div', { class: 'hroom-body' },
        el('div', { class: 'room-name', text: item.institution_name }),
        el('div', { text: item.room_name + ' №' + item.room_number }),
        el('div', { text: CW.fmtRange(item.start_time, item.end_time) }),
        el('div', { text: 'Стоимость: ' + CW.fmtMoney(item.total_price) }),
        el('div', { class: 'status-tag', text: 'Статус: ' + item.status })),
      el('div', { class: 'hroom-action' },
        cancellable
          ? el('button', { class: 'btn', type: 'button', text: 'Отменить бронь', onclick: () => openCancel(item) })
          : null));
  }

  async function load(force) {
    try {
      const data = await CW.get('/api/my/bookings');
      const signature = JSON.stringify(data.bookings);
      if (!force && signature === shown) return;
      shown = signature;
      const keep = list.scrollLeft;
      list.replaceChildren(...(data.bookings.length
        ? data.bookings.map(card)
        : [el('div', { class: 'notice', text: 'У вас нет действующих броней.' })]));
      list.scrollLeft = keep;
    } catch (err) {
      if (err.status === 401) location.reload();
    }
  }

  content.append(el('h1', { class: 'title', text: 'Мои брони' }), list);
  load(true);
  // Статусы меняются без действий пользователя (администратор подтвердил бронь, время вышло)
  setInterval(() => load(false), 8000);
})();
