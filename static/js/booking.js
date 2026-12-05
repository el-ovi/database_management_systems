/* Окно 1ЗапБр: запрос на бронирование.
   Используется на главной странице, странице учреждения и (позже) странице
   локального администратора с options.asStaff = true. */
(function () {
  'use strict';

  const el = CW.el;
  const DAY = 1440; // минут в сутках

  const toMin = (text) => {
    const [h, m] = String(text).split(':');
    return parseInt(h, 10) * 60 + parseInt(m, 10);
  };
  const toText = (min) => CW.pad(Math.floor(min / 60)) + ':' + CW.pad(min % 60);
  const isoDate = (d) => d.getFullYear() + '-' + CW.pad(d.getMonth() + 1) + '-' + CW.pad(d.getDate());

  // Минуты от начала суток для строки вида 2026-10-30T14:00:00, с обрезкой по границам суток
  function minutesOf(isoText, day) {
    const dayStart = new Date(day + 'T00:00:00').getTime();
    const diff = (new Date(isoText).getTime() - dayStart) / 60000;
    return Math.max(0, Math.min(DAY, diff));
  }

  /* Шкала времени на сутки. Занятые чужими бронями отрезки серые, справа к ним примыкает
     более тёмный отрезок времени на уборку. Выбранная бронь бирюзовая, её время на уборку
     тёмно-синее (при пересечении с чужой бронью оба отрезка красные).
     Над отрезками подписано время начала, под ними время конца основной части брони. */
  function renderTimeline(host, busy, day, selStart, selEnd, cleaning) {
    const pct = (min) => (min / DAY * 100) + '%';
    const width = (from, to) => (Math.max(0, Math.min(to, DAY) - from) / DAY * 100) + '%';
    const track = el('div', { class: 'tl-track' });
    const wrap = el('div', { class: 'tl' }, track);

    for (const hour of [0, 6, 12, 18, 24]) {
      track.append(el('div', { class: 'tl-tick', style: 'left:' + pct(hour * 60) }));
      wrap.append(el('div', {
        class: 'tl-lab tl-hour',
        style: 'left:' + pct(hour * 60),
        text: CW.pad(hour) + ':00',
      }));
    }

    // Начало и конец основной части брони (в минутах от начала суток, без обрезки по сутками)
    const ranges = busy.map((b) => [minutesOf(b.start_time, day), minutesOf(b.end_time, day)]);
    ranges.forEach(([from, to]) => {
      track.append(
        el('div', {
          class: 'tl-busy',
          style: 'left:' + pct(from) + ';width:' + width(from, to),
          title: 'Занято ' + toText(from) + ' - ' + toText(to),
        }),
        el('div', {
          class: 'tl-busy-clean',
          style: 'left:' + pct(to) + ';width:' + width(to, to + cleaning),
          title: 'Время на уборку до ' + toText(Math.min(to + cleaning, DAY)),
        }));
      wrap.append(
        el('div', { class: 'tl-lab up', style: 'left:' + pct(from), text: toText(from) }),
        el('div', { class: 'tl-lab down', style: 'left:' + pct(to), text: toText(to) }));
    });

    if (selEnd > selStart) {
      // Бронь вместе с уборкой не должна пересекаться ни с одной чужой (в том числе с её уборкой)
      const conflict = ranges.some(([from, to]) => selStart < to + cleaning && selEnd + cleaning > from);
      const mod = conflict ? ' conflict' : '';
      track.append(
        el('div', {
          class: 'tl-sel' + mod,
          style: 'left:' + pct(selStart) + ';width:' + width(selStart, selEnd),
          title: 'Ваша бронь ' + toText(selStart) + ' - ' + toText(selEnd),
        }),
        el('div', {
          class: 'tl-sel-clean' + mod,
          style: 'left:' + pct(selEnd) + ';width:' + width(selEnd, selEnd + cleaning),
          title: 'Время на уборку после вашей брони (' + cleaning + ' мин)',
        }));
    }
    host.replaceChildren(wrap);
  }

  CW.openBooking = async function (institution, options) {
    options = options || {};
    if (!CW.user) {
      CW.openLogin();
      return;
    }

    const win = CW.openModal({ title: 'Запрос на бронирование в ' + institution.name });
    win.body.append(el('p', { class: 'muted', text: 'Загрузка...' }));

    let rooms;
    let info;
    try {
      const [roomData, infoData] = await Promise.all([
        CW.get('/api/rooms?institution_id=' + institution.institution_id),
        CW.get('/api/institution?id=' + institution.institution_id),
      ]);
      rooms = roomData.rooms;
      info = infoData;
    } catch (err) {
      win.body.replaceChildren(el('div', { class: 'error-panel', text: err.message }));
      return;
    }
    if (rooms.length === 0) {
      win.body.replaceChildren(el('p', { text: 'В этом учреждении пока нет комнат для бронирования.' }));
      return;
    }

    // Рабочие часы: если закрытие не позже открытия, работаем до конца суток
    const openMin = toMin(info.opening_time);
    let closeMin = toMin(info.closing_time);
    if (closeMin <= openMin) closeMin = DAY - 1;

    // ---------- Поля ----------
    const roomSelect = el('select', {}, rooms.map((r) =>
      el('option', { value: r.room_id, text: '№' + r.number + ' ' + r.name })));
    if (options.roomId) roomSelect.value = String(options.roomId);
    const tariffSelect = el('select');
    // Календарь выделяет цветом дни, на которые у выбранной комнаты уже есть брони
    const dateField = CW.dateField({
      min: isoDate(new Date()),
      loadMarked: async (year, month) => {
        const data = await CW.get('/api/booked_days?room_id=' + roomSelect.value + '&month=' + year + '-' + CW.pad(month));
        return data.days;
      },
    });
    const dateInput = {
      get value() { return dateField.get() || ''; },
      set value(iso) { dateField.set(iso); },
    };
    const startPair = CW.timePair('10:00');
    const endPair = CW.timePair('11:00');
    const timeline = el('div');
    const totalLine = el('div', { class: 'total-line' });
    const cleaningNote = el('div', { class: 'muted', style: 'font-size:13px' });
    const showCleaningNote = (minutes) => {
      cleaningNote.textContent = 'Тёмно-синим показано время на уборку: к концу брони автоматически добавляется '
        + minutes + ' минут.';
    };
    showCleaningNote(15);
    const nameInput = el('input', { type: 'text', maxlength: 150 });
    const phoneInput = el('input', { type: 'tel', maxlength: 20, placeholder: '+79991234567' });
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: 'Оставить заявку' });

    if (!options.asStaff) {
      // По умолчанию подставляем данные клиента, их можно изменить
      nameInput.value = CW.user.full_name || '';
      phoneInput.value = CW.user.phone || '';
    }

    const field = (label, ...nodes) => el('div', { class: 'field' }, el('label', { text: label }), ...nodes);
    win.body.replaceChildren(
      field('Выберите комнату', roomSelect),
      field('Выберите тариф', tariffSelect),
      field('Дата', dateField.el),
      // Время начала и конца в одной строке, под ними одна временная шкала
      el('div', { class: 'time-row' },
        field('Время начала брони', startPair.el),
        field('Время конца брони', endPair.el)),
      timeline,
      cleaningNote,
      totalLine,
      field('Имя клиента', nameInput),
      field('Телефон', phoneInput));
    win.foot.append(error, submit);

    // ---------- Начальные значения: ближайший свободный по расписанию час ----------
    const now = new Date();
    let day = new Date(now);
    let startMin = Math.max(openMin, (now.getHours() + 1) * 60);
    if (startMin + 60 > closeMin) {
      day.setDate(day.getDate() + 1);
      startMin = openMin;
    }
    dateField.set(isoDate(day));
    startPair.set(toText(startMin));
    endPair.set(toText(Math.min(startMin + 60, closeMin)));

    // ---------- Логика ----------
    let busy = [];
    let cleaning = 15;    // уточняется ответом сервера (config.CLEANING_MINUTES)

    function fillTariffs() {
      const room = rooms.find((r) => String(r.room_id) === roomSelect.value);
      tariffSelect.replaceChildren(...room.tariffs.map((t) =>
        el('option', { value: t.tariff_id, text: t.name + ', ' + CW.fmtPrice(t.price_per_hour) })));
      if (room.tariffs.length === 0) {
        tariffSelect.append(el('option', { value: '', text: 'У комнаты нет тарифов' }));
      }
    }

    function selected() {
      return { start: toMin(startPair.get()), end: toMin(endPair.get()) };
    }

    function redraw() {
      const { start, end } = selected();
      renderTimeline(timeline, busy, dateInput.value, start, end, cleaning);

      const room = rooms.find((r) => String(r.room_id) === roomSelect.value);
      const tariff = room.tariffs.find((t) => String(t.tariff_id) === tariffSelect.value);
      if (tariff && end > start) {
        totalLine.textContent = 'Итого: ' + CW.fmtMoney((end - start) / 60 * tariff.price_per_hour);
      } else {
        totalLine.textContent = '';
      }
    }

    async function loadBusy() {
      if (!dateInput.value) return;
      try {
        const data = await CW.get('/api/day_bookings?room_id=' + roomSelect.value + '&date=' + dateInput.value);
        busy = data.bookings;
        cleaning = data.cleaning_minutes;
        showCleaningNote(cleaning);
      } catch (err) {
        busy = [];
      }
      redraw();
    }

    roomSelect.addEventListener('change', () => { fillTariffs(); loadBusy(); dateField.refreshMarks(); });
    tariffSelect.addEventListener('change', redraw);
    dateField.onChange(loadBusy);
    startPair.onChange(redraw);
    endPair.onChange(redraw);

    fillTariffs();
    loadBusy();

    // ---------- Отправка ----------
    function fail(message) {
      error.textContent = message;
      error.hidden = !message;
    }

    submit.addEventListener('click', async () => {
      fail('');
      const { start, end } = selected();
      if (!tariffSelect.value) return fail('У выбранной комнаты нет тарифов');
      if (!dateInput.value) return fail('Укажите дату');
      if (end <= start) return fail('Время конца должно быть позже времени начала');
      if (start < openMin || end > closeMin) {
        return fail('Бронь должна укладываться в часы работы: ' + toText(openMin) + ' - ' + toText(closeMin));
      }
      if (new Date(dateInput.value + 'T' + toText(start) + ':00') <= new Date()) {
        return fail('Время начала уже прошло');
      }
      if (!phoneInput.value.trim()) return fail('Укажите телефон');

      submit.disabled = true;
      try {
        const result = await CW.post('/api/bookings', {
          room_id: Number(roomSelect.value),
          tariff_id: Number(tariffSelect.value),
          date: dateInput.value,
          start: toText(start),
          end: toText(end),
          contact_name: nameInput.value,
          contact_phone: phoneInput.value,
          as_staff: !!options.asStaff,
        });
        win.body.replaceChildren(
          el('div', { class: 'ok-panel', text: options.asStaff
            ? 'Заявка создана. Она появилась в блоке «Запросы бронирования».'
            : 'Заявка отправлена. Подтвердите бронь у администратора на месте.' }),
          el('p', { text: 'Номер заявки: ' + result.booking_id }),
          el('p', { text: 'Стоимость: ' + CW.fmtMoney(result.total_price) }));
        win.foot.replaceChildren(el('button', { class: 'btn btn-wide', type: 'button', text: 'Закрыть', onclick: win.close }));
        if (options.onDone) options.onDone(result);
      } catch (err) {
        fail(err.message);
        if (err.status === 409) loadBusy();
      } finally {
        submit.disabled = false;
      }
    });
  };
})();
