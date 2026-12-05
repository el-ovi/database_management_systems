/* Окно ЛокАдКомнЧек: брони одной комнаты на выбранные сутки на длинной временной шкале. */
(function () {
  'use strict';

  const el = CW.el;
  const DAY = 1440;          // минут в сутках
  const PX_PER_HOUR = 80;    // ширина одного часа на шкале в пикселях
  const px = (min) => min / 60 * PX_PER_HOUR;
  const toText = (min) => CW.pad(Math.floor(min / 60)) + ':' + CW.pad(min % 60);
  const isoDate = (d) => d.getFullYear() + '-' + CW.pad(d.getMonth() + 1) + '-' + CW.pad(d.getDate());

  // Минуты от начала выбранных суток; значения могут выходить за 0..1440, если бронь заходит на соседние сутки
  const minutesFrom = (iso, day) => (new Date(iso).getTime() - new Date(day + 'T00:00:00').getTime()) / 60000;

  /* Расставляет подписи в одной строке так, чтобы они не налезали друг на друга:
     если подпись слишком близко к предыдущей, она поднимается на следующий уровень. */
  function placeLabels(items) {
    const MIN_GAP = 40;
    const lastX = [];
    return items.sort((a, b) => a.x - b.x).map((item) => {
      let level = 0;
      while (lastX[level] !== undefined && item.x - lastX[level] < MIN_GAP) level += 1;
      lastX[level] = item.x;
      return { ...item, level };
    });
  }

  function renderTimeline(host, bookings, day, cleaning) {
    const wrap = el('div', { class: 'tlw', style: 'width:' + px(DAY) + 'px' });
    const track = el('div', { class: 'tlw-track' });
    wrap.append(track);

    for (let hour = 0; hour <= 24; hour += 1) {
      const x = px(hour * 60);
      track.append(el('div', { class: 'tlw-tick', style: 'left:' + x + 'px' }));
      wrap.append(el('div', { class: 'tlw-hour', style: 'left:' + x + 'px', text: CW.pad(hour % 24 === 0 && hour ? 24 : hour) + ':00' }));
    }

    const starts = [];
    const ends = [];
    for (const b of bookings) {
      const from = minutesFrom(b.start_time, day);
      const to = minutesFrom(b.end_time, day);
      const mainFrom = Math.max(0, from);
      const mainTo = Math.min(DAY, to);
      const title = toText(Math.max(0, from)) + ' - ' + toText(Math.min(DAY, to)) + ', ' + b.status;

      if (mainTo > mainFrom) {
        track.append(el('div', {
          class: 'tlw-main',
          style: 'left:' + px(mainFrom) + 'px;width:' + px(mainTo - mainFrom) + 'px',
          title,
        }));
      }
      // Время на уборку сразу после брони
      const cleanFrom = Math.max(0, to);
      const cleanTo = Math.min(DAY, to + cleaning);
      if (cleanTo > cleanFrom) {
        track.append(el('div', {
          class: 'tlw-clean',
          style: 'left:' + px(cleanFrom) + 'px;width:' + px(cleanTo - cleanFrom) + 'px',
          title: 'Уборка ' + toText(cleanFrom) + ' - ' + toText(cleanTo),
        }));
      }
      // Ярлыки точного времени ставим только если сам момент попал в выбранные сутки
      if (from >= 0 && from <= DAY) starts.push({ x: px(from), text: toText(from) });
      if (to >= 0 && to <= DAY) ends.push({ x: px(to), text: toText(to) });
    }

    for (const lab of placeLabels(starts)) {
      wrap.append(el('div', { class: 'tlw-lab up', style: 'left:' + lab.x + 'px;top:' + (2 + lab.level * 15) + 'px', text: lab.text }));
    }
    for (const lab of placeLabels(ends)) {
      wrap.append(el('div', { class: 'tlw-lab down', style: 'left:' + lab.x + 'px;top:' + (64 + lab.level * 15) + 'px', text: lab.text }));
    }
    host.replaceChildren(wrap);
  }

  CW.openRoomDay = function (room) {
    const win = CW.openModal({ title: 'Брони комнаты №' + room.number + ' ' + room.name });
    // Даты с бронями этой комнаты выделяются в календаре (вместе с завершёнными: администратору важна и история)
    const dateField = CW.dateField({
      value: isoDate(new Date()),
      loadMarked: async (year, month) => {
        const data = await CW.get('/api/booked_days?room_id=' + room.room_id + '&month=' + year + '-' + CW.pad(month) + '&history=1');
        return data.days;
      },
    });
    const date = { get value() { return dateField.get() || ''; } };
    const scroller = el('div', { class: 'tlw-scroll' });
    const list = el('div', { class: 'day-list' });
    const error = el('div', { class: 'error-panel', hidden: true });

    win.body.append(
      el('div', { class: 'field' }, el('label', { text: 'Дата' }), dateField.el),
      error,
      scroller,
      el('div', { class: 'legend' },
        el('span', { class: 'swatch main' }), 'Бронь',
        el('span', { class: 'swatch clean' }), 'Время на уборку'),
      list);

    // Строка списка: время, статус и кнопка. «В процессе» можно окончить досрочно,
    // запрос «создана» или «активна» можно отменить; завершённую бронь изменить нельзя.
    function bookingRow(b) {
      const running = b.status === 'в процессе';
      const request = b.status === 'создана' || b.status === 'активна';
      const button = el('button', {
        class: 'btn btn-light small-btn',
        type: 'button',
        text: running ? 'Отменить бронь' : 'Отменить запрос',
        disabled: !running && !request,
        title: running ? 'Окончить бронь' : request ? 'Отменить запрос брони' : 'Эту бронь изменить нельзя',
        onclick: () => (running ? confirmFinish(b) : confirmCancelRequest(b)),
      });
      return el('div', { class: 'day-row' },
        el('div', {}, el('div', { text: CW.fmtRange(b.start_time, b.end_time) }), el('div', { class: 'muted', text: b.status })),
        button);
    }

    // Отмена запроса брони: клиент с учётной записью получит уведомление, время освободится
    function confirmCancelRequest(b) {
      const sure = CW.openModal({ title: 'Отмена запроса брони' });
      const fail = el('div', { class: 'error-panel', hidden: true });
      sure.body.append(
        el('p', { text: 'Отменить запрос брони на ' + CW.fmtRange(b.start_time, b.end_time) + '?' }),
        el('p', { class: 'muted', text: b.has_account
          ? 'Клиент получит уведомление об отмене. Это время станет доступно для других броней.'
          : 'Это время станет доступно для других броней.' }));
      sure.foot.append(fail, el('div', { class: 'foot-row' },
        el('button', {
          class: 'btn', type: 'button', text: 'Да, отменить',
          onclick: async () => {
            try {
              await CW.post('/api/booking/cancel', { booking_id: b.booking_id });
              sure.close();
              document.dispatchEvent(new CustomEvent('cw:rooms-changed'));
              load();
            } catch (err) {
              fail.textContent = err.message;
              fail.hidden = false;
              load();
            }
          },
        }),
        el('button', { class: 'btn btn-light', type: 'button', text: 'Нет', onclick: sure.close })));
    }

    function confirmFinish(b) {
      const sure = CW.openModal({ title: 'Окончание брони' });
      const fail = el('div', { class: 'error-panel', hidden: true });
      sure.body.append(
        el('p', { text: 'Вы уверены, что хотите окончить бронь?' }),
        el('p', { class: 'muted', text: CW.fmtRange(b.start_time, b.end_time) + '. Бронь станет завершённой, комната перейдёт на уборку.' }));
      sure.foot.append(fail, el('div', { class: 'foot-row' },
        el('button', {
          class: 'btn', type: 'button', text: 'Да',
          onclick: async () => {
            try {
              await CW.post('/api/booking/finish', { booking_id: b.booking_id });
              sure.close();
              document.dispatchEvent(new CustomEvent('cw:rooms-changed'));
              load();
            } catch (err) {
              fail.textContent = err.message;
              fail.hidden = false;
              load();
            }
          },
        }),
        el('button', { class: 'btn btn-light', type: 'button', text: 'Нет', onclick: sure.close })));
    }

    let loading = 0;
    async function load() {
      if (!date.value) return;
      const ticket = ++loading;
      error.hidden = true;
      try {
        const data = await CW.get('/api/shift/day?room_id=' + room.room_id + '&date=' + date.value);
        if (ticket !== loading) return;      // пока грузилось, дату сменили
        renderTimeline(scroller, data.bookings, date.value, data.cleaning_minutes);

        list.replaceChildren(...(data.bookings.length
          ? data.bookings.map(bookingRow)
          : [el('div', { class: 'muted', text: 'На эту дату броней нет.' })]));

        // Показываем нужную часть шкалы: первую бронь дня или текущее время
        const first = data.bookings.length ? minutesFrom(data.bookings[0].start_time, date.value) : null;
        const now = new Date();
        const target = first !== null ? Math.max(0, first) : (date.value === isoDate(now) ? now.getHours() * 60 : 8 * 60);
        scroller.scrollLeft = Math.max(0, px(target) - 60);
      } catch (err) {
        if (ticket !== loading) return;
        error.textContent = err.message;
        error.hidden = false;
      }
    }
    dateField.onChange(() => load());
    load();
  };
})();
