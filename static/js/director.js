/* Страница 2.1: директор. Данные учреждения и сотрудники. */
(async function () {
  'use strict';

  const el = CW.el;
  await CW.start();

  const content = document.getElementById('content');
  if (!CW.user) {
    CW.needLogin(content);
    return;
  }

  const instId = Number(new URLSearchParams(location.search).get('institution_id'));
  const staffBox = el('div');
  const title = el('h1', { class: 'title' });
  let info = null;

  // ---------- Загрузка и проверка роли ----------
  try {
    const role = await CW.get('/api/my/role?institution_id=' + instId);
    if (role.role !== 'директор') {
      location.replace('/my.html');
      return;
    }
  } catch (err) {
    location.replace('/my.html');
    return;
  }

  async function loadInfo() {
    info = await CW.get('/api/institution?id=' + instId);
    title.textContent = info.name;
    document.title = info.name + ' - coworking.local';
  }

  // ---------- Сотрудники ----------
  function staffPanel(person) {
    const isDirector = person.role === 'директор';
    return el('div', {
        class: 'panel staff' + (isDirector ? '' : ' clickable'),
        onclick: isDirector ? null : () => openRemove(person),
      },
      el('div', { class: 'staff-name', text: person.full_name || person.login }),
      el('div', { class: 'staff-role', text: CW.capitalize(person.role) }));
  }

  let roles = [];
  async function loadStaff() {
    try {
      const data = await CW.get('/api/staff?institution_id=' + instId);
      roles = data.roles;
      staffBox.replaceChildren(
        el('div', { class: 'staff-list' }, data.staff.map(staffPanel)),
        el('button', { class: 'add-tile', type: 'button', onclick: openAdd },
          el('span', { class: 'plus', text: '+' }), 'Добавить сотрудника'));
    } catch (err) {
      staffBox.replaceChildren(el('div', { class: 'error-panel', text: err.message }));
    }
  }

  // Окно СотрУд
  function openRemove(person) {
    const win = CW.openModal({ title: 'Удаление сотрудника учреждения' });
    const error = el('div', { class: 'error-panel', hidden: true });
    win.body.append(el('p', { text: 'Вы уверены, что хотите удалить сотрудника из учреждения?' }));
    win.foot.append(error, el('div', { class: 'foot-row' },
      el('button', {
        class: 'btn', type: 'button', text: 'Да',
        onclick: async () => {
          try {
            await CW.post('/api/staff/delete', { employee_id: person.employee_id });
            win.close();
            loadStaff();
          } catch (err) {
            error.textContent = err.message;
            error.hidden = false;
          }
        },
      }),
      el('button', { class: 'btn btn-light', type: 'button', text: 'Нет', onclick: win.close })));
  }

  // Окно ОтказСотр
  function openRefused() {
    CW.openMessage('Отказ предоставления данных клиента',
      'Клиент отказался от предоставления данных своей учетной записи для создания учетной записи сотрудника.');
  }

  // Окно СотрДоб: поиск пользователя по началу номера, выбор или регистрация, затем роль
  function openAdd() {
    let requestId = null;
    let timer = null;
    let finished = false;
    let searchTicket = 0;
    let lastClients = [];

    const win = CW.openModal({
      title: 'Добавление нового сотрудника организации',
      onClose: () => {
        clearInterval(timer);
        if (requestId && !finished) CW.post('/api/staff/request/cancel', { request_id: requestId }).catch(() => {});
      },
    });

    const phone = el('input', { type: 'tel', maxlength: 20, placeholder: '+7900', autocomplete: 'off' });
    const found = el('div', { class: 'found-list', hidden: true });
    // Защита данных пользователей: поиск начинается, только когда введена значимая часть номера
    const MIN_SEARCH_DIGITS = 7;
    const searchHint = el('div', { class: 'muted', style: 'font-size:13px;margin:-6px 0 10px', text: 'Поиск начнётся, когда введено не менее ' + MIN_SEARCH_DIGITS + ' цифр номера.' });
    const status = el('div', { class: 'status-line', hidden: true });
    const fullName = el('input', { type: 'text', maxlength: 150 });
    const roleSelect = el('select', {}, roles.map((r) => el('option', { value: r, text: CW.capitalize(r) })));
    const details = el('div', { hidden: true },
      el('div', { class: 'field' }, el('label', { text: 'ФИО' }), fullName),
      el('div', { class: 'field' }, el('label', { text: 'Роль' }), roleSelect));
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: 'Добавить сотрудника', hidden: true });

    win.body.append(
      el('div', { class: 'field' }, el('label', { text: 'Номер телефона сотрудника' }), phone),
      searchHint, found, status, details);
    win.foot.append(error, submit);

    function say(text) {
      status.textContent = text;
      status.hidden = !text;
    }
    function fail(text) {
      error.textContent = text;
      error.hidden = !text;
    }

    // Показывает выбор роли: пользователь согласился (или только что зарегистрирован директором)
    function showDetails(name) {
      found.hidden = true;
      searchHint.hidden = true;
      if (name) {
        fullName.value = name;
        fullName.disabled = true;   // имя из учётной записи клиента не меняем
      }
      details.hidden = false;
      submit.hidden = false;
    }

    function waitForAnswer() {
      timer = setInterval(async () => {
        try {
          const data = await CW.get('/api/staff/request/status?id=' + encodeURIComponent(requestId));
          if (data.status === 'granted') {
            clearInterval(timer);
            say('Клиент предоставил данные. Выберите роль сотрудника.');
            showDetails(data.full_name);
          } else if (data.status === 'refused') {
            finished = true;
            win.close();
            openRefused();
          } else if (data.status !== 'pending') {
            clearInterval(timer);
            requestId = null;
            say('Клиент не ответил на запрос. Выберите пользователя ещё раз.');
            phone.disabled = false;
            found.hidden = false;
          }
        } catch (err) {
          clearInterval(timer);
          say('');
          fail(err.message);
          phone.disabled = false;
          found.hidden = false;
        }
      }, 2000);
    }

    // Выбран найденный пользователь: отправляем ему запрос на согласие
    async function pick(client) {
      fail('');
      searchTicket += 1;
      try {
        const data = await CW.post('/api/staff/request', { institution_id: instId, phone: client.phone });
        requestId = data.request_id;
        phone.value = client.phone;
        phone.disabled = true;
        found.hidden = true;
        searchHint.hidden = true;
        say('Запрос отправлен клиенту. Ожидаем ответа...');
        waitForAnswer();
      } catch (err) {
        fail(err.message);
      }
    }

    // Кнопка «+»: регистрируем нового пользователя и сразу переходим к назначению роли
    function register() {
      fail('');
      CW.openRegister({
        phone: phone.value,
        forStaff: {
          institutionId: instId,
          onCreated: (created) => {
            requestId = created.request_id;
            searchTicket += 1;
            phone.value = created.phone;
            phone.disabled = true;
            searchHint.hidden = true;
            say('Пользователь зарегистрирован. Выберите роль сотрудника.');
            showDetails(created.full_name);
          },
        },
      });
    }

    function drawFound(prefix, clients) {
      lastClients = clients;
      const items = clients.map((client) => el('button', {
        class: 'found-item',
        type: 'button',
        disabled: client.is_employee,
        title: client.is_employee ? 'Уже работает в этом учреждении' : null,
        onclick: () => pick(client),
      },
      el('span', { text: client.phone }),
      el('span', { text: client.is_employee ? 'уже сотрудник' : (client.full_name || client.login) })));
      // Кнопка «+» в самом низу появляется, если пользователя с таким номером нет
      const exact = clients.some((client) => client.phone === prefix);
      if (!exact) {
        items.push(el('button', { class: 'found-add', type: 'button', title: 'Зарегистрировать нового пользователя', 'aria-label': 'Добавить нового пользователя', text: '+', onclick: register }));
      }
      found.replaceChildren(...items);
      found.hidden = false;
    }

    // Поиск по базе при вводе каждого символа; ответ устаревшего запроса отбрасывается
    async function search() {
      const mine = ++searchTicket;
      fail('');
      lastClients = [];
      if (phone.value.replace(/\D/g, '').length < MIN_SEARCH_DIGITS) {
        // Слишком короткое начало номера: запрос не отправляется
        found.hidden = true;
        found.replaceChildren();
        searchHint.hidden = false;
        return;
      }
      searchHint.hidden = true;
      try {
        const data = await CW.get('/api/clients/search?institution_id=' + instId + '&phone=' + encodeURIComponent(phone.value));
        if (mine !== searchTicket) return;
        if (!data.prefix) {
          found.hidden = true;
          return;
        }
        drawFound(data.prefix, data.clients);
      } catch (err) {
        if (mine === searchTicket) fail(err.message);
      }
    }
    phone.addEventListener('input', search);
    phone.addEventListener('keydown', (e) => {
      // Enter выбирает пользователя, если он единственный подходящий
      if (e.key !== 'Enter') return;
      const available = lastClients.filter((c) => !c.is_employee);
      if (available.length === 1 && !phone.disabled) pick(available[0]);
    });

    submit.addEventListener('click', async () => {
      fail('');
      const nameError = fullName.disabled ? '' : CW.checkFullName(fullName.value);
      if (nameError) return fail(nameError);
      submit.disabled = true;
      try {
        await CW.post('/api/staff/add', {
          request_id: requestId, role: roleSelect.value, full_name: fullName.value,
        });
        finished = true;
        win.close();
        loadStaff();
      } catch (err) {
        fail(err.message);
        submit.disabled = false;
      }
    });
    phone.focus();
  }

  // ---------- Страница ----------
  try {
    await loadInfo();
  } catch (err) {
    content.append(el('div', { class: 'error-panel', text: err.message }));
    return;
  }
  content.append(
    title,
    el('div', { class: 'block' },
      el('button', {
        class: 'btn', type: 'button', text: 'Изменить данные учреждения',
        onclick: () => CW.openInstitutionForm({ institution: info, onSaved: loadInfo }),
      })),
    el('div', { class: 'block' }, el('h2', { text: 'Сотрудники' }), staffBox));
  loadStaff();
})();
