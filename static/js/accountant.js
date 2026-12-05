/* Страница 2.5: бухгалтер. Формирование отчётов за период. */
(async function () {
  'use strict';

  const el = CW.el;
  const instId = await CW.guardRole('бухгалтер');
  if (!instId) return;

  const content = document.getElementById('content');
  const XLSX_TYPE = { description: 'Таблица Excel', accept: { 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'] } };

  const REPORTS = [
    { kind: 'bookings', title: 'Количество броней по комнатам' },
    { kind: 'income', title: 'Доход коворкинга' },
  ];

  // ---------- Форма ----------
  const toLocalInput = (d) => d.getFullYear() + '-' + CW.pad(d.getMonth() + 1) + '-' + CW.pad(d.getDate())
    + 'T' + CW.pad(d.getHours()) + ':' + CW.pad(d.getMinutes());

  const now = new Date();
  const from = el('input', { type: 'datetime-local' });
  const to = el('input', { type: 'datetime-local' });
  from.value = toLocalInput(new Date(now.getFullYear(), now.getMonth(), 1));
  to.value = toLocalInput(now);

  const submit = el('button', { class: 'btn', type: 'button', text: 'Формировать отчеты' });
  const error = el('div', { class: 'error-panel', hidden: true });
  const result = el('div', { class: 'report-list' });

  function fail(message) {
    error.textContent = message;
    error.hidden = !message;
  }

  // ---------- Получение и сохранение файла ----------
  async function fetchReport(report) {
    const query = 'institution_id=' + instId + '&from=' + encodeURIComponent(from.value) + '&to=' + encodeURIComponent(to.value);
    const response = await fetch('/api/report/' + report.kind + '?' + query, { credentials: 'same-origin' });
    if (!response.ok) {
      let message = 'Не удалось сформировать отчёт';
      try { message = (await response.json()).error || message; } catch (e) { /* ответ без тела */ }
      throw new Error(message);
    }
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
    return { ...report, name: match ? decodeURIComponent(match[1]) : report.kind + '.xlsx', blob: await response.blob() };
  }

  // Где есть окно выбора места сохранения - открываем его, иначе обычная загрузка браузера
  async function save(file) {
    if (window.showSaveFilePicker) {
      const handle = await window.showSaveFilePicker({ suggestedName: file.name, types: [XLSX_TYPE] });
      const writer = await handle.createWritable();
      await writer.write(file.blob);
      await writer.close();
      return;
    }
    const url = URL.createObjectURL(file.blob);
    const link = el('a', { href: url, download: file.name });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  function row(file, state) {
    const button = el('button', { class: 'btn btn-light', type: 'button', text: 'Сохранить' });
    button.addEventListener('click', async () => {
      try {
        await save(file);
        state.textContent = 'Сохранён';
      } catch (err) {
        if (err.name !== 'AbortError') fail(err.message);
      }
    });
    return el('div', { class: 'panel report-row' },
      el('div', {}, el('div', { class: 'room-name', text: file.title }), el('div', { class: 'muted', text: file.name })),
      el('div', { class: 'report-actions' }, state, button));
  }

  async function generate() {
    fail('');
    result.replaceChildren();
    if (!from.value || !to.value) return fail('Укажите начало и конец отчётного периода');
    if (to.value < from.value) return fail('Конец периода раньше его начала');

    submit.disabled = true;
    try {
      const files = [];
      for (const report of REPORTS) files.push(await fetchReport(report));

      // Сразу предлагаем сохранить каждый файл. Если браузер требует нового нажатия
      // для следующего окна выбора, файл остаётся в списке с кнопкой «Сохранить».
      const rows = [];
      for (const file of files) {
        const state = el('span', { class: 'muted', text: 'Готов' });
        rows.push(row(file, state));
        result.append(rows[rows.length - 1]);
        try {
          await save(file);
          state.textContent = 'Сохранён';
        } catch (err) {
          state.textContent = err.name === 'AbortError' ? 'Не сохранён' : 'Нажмите «Сохранить»';
        }
      }
    } catch (err) {
      fail(err.message);
    } finally {
      submit.disabled = false;
    }
  }
  submit.addEventListener('click', generate);

  content.append(
    el('h1', { class: 'title', text: 'Формирование отчетов' }),
    el('div', { class: 'report-form' },
      el('div', { class: 'field' }, el('label', { text: 'Начало отчётного периода' }), from),
      el('div', { class: 'field' }, el('label', { text: 'Конец отчётного периода' }), to),
      submit),
    el('p', { class: 'muted', text: 'В отчёты попадают завершённые брони, оплаченные в выбранный период.' }),
    error, result);
})();
