/* Общий код всех страниц: запросы к серверу, шапка, окна, вход и регистрация. */
(function () {
  'use strict';

  const CW = { user: null };
  window.CW = CW;

  // ---------- Построение элементов ----------

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else if (value === true) node.setAttribute(key, '');
      else node.setAttribute(key, value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }
  CW.el = el;

  // ---------- Запросы к серверу ----------

  function getCookie(name) {
    const prefix = name + '=';
    for (const part of document.cookie.split(';')) {
      const item = part.trim();
      if (item.startsWith(prefix)) {
        return decodeURIComponent(item.slice(prefix.length));
      }
    }
    return '';
  }

  async function request(method, url, body) {
    const options = { method, credentials: 'same-origin', headers: {} };
    if (method === 'POST') {
      const csrfToken = getCookie('cw_csrf');
      if (csrfToken) {
        options.headers['X-CSRF-Token'] = csrfToken;
      }
    }
    if (body !== undefined) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    const response = await fetch(url, options);
    let data = {};
    try { data = await response.json(); } catch (e) { /* ответ без тела */ }
    if (!response.ok) {
      const error = new Error(data.error || 'Ошибка запроса');
      error.status = response.status;
      throw error;
    }
    return data;
  }
  CW.get = (url) => request('GET', url);
  CW.post = (url, body) => request('POST', url, body || {});

  // ---------- Форматирование ----------

  CW.fmtRating = (value) => (value === null || value === undefined ? 'нет оценок' : Number(value).toFixed(1));
  CW.fmtPrice = (value) => {
    if (value === null || value === undefined) return 'тариф не задан';
    return Number(value).toLocaleString('ru-RU', { maximumFractionDigits: 2 }) + ' руб./час';
  };
  CW.fmtMoney = (value) => Number(value).toLocaleString('ru-RU', { maximumFractionDigits: 2 }) + ' руб.';
  CW.fmtDateTime = (iso) => {
    const d = new Date(iso);
    return CW.pad(d.getDate()) + '.' + CW.pad(d.getMonth() + 1) + '.' + d.getFullYear()
      + ' ' + CW.pad(d.getHours()) + ':' + CW.pad(d.getMinutes());
  };
  // Период брони: если начало и конец в один день, дата пишется один раз
  CW.fmtRange = (startIso, endIso) => {
    const a = CW.fmtDateTime(startIso);
    const b = CW.fmtDateTime(endIso);
    return a.slice(0, 10) === b.slice(0, 10) ? a + ' - ' + b.slice(11) : a + ' - ' + b;
  };
  CW.capitalize = (text) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : '');
  CW.pad = (n) => String(n).padStart(2, '0');

  CW.photo = (name) => (name
    ? el('img', { src: '/uploads/' + encodeURIComponent(name), alt: '' })
    : el('div', { class: 'photo-empty', text: 'Нет фото' }));

  CW.AMENITIES = [
    ['wifi', 'Wi-Fi'], ['coffee', 'Кофе'], ['cafeteria', 'Кафетерий'],
    ['printer', 'Принтер'], ['parking', 'Парковка'], ['air_conditioning', 'Кондиционер'],
  ];

  // Горизонтальная таблица: в первой строке удобства, во второй "+" у имеющихся
  CW.amenityTable = (data) => el('div', { class: 'amen-wrap' },
    el('table', { class: 'amen' },
      el('tr', {}, CW.AMENITIES.map(([, label]) => el('th', { text: label }))),
      el('tr', {}, CW.AMENITIES.map(([key]) => el('td', { text: data[key] ? '+' : '' })))));

  CW.reviewPanel = (review) => el('div', { class: 'panel review' },
    el('div', { class: 'review-top' },
      el('span', { text: review.login }),
      el('span', { text: 'Оценка: ' + review.rating + ' из 5' })),
    review.comment ? el('div', { class: 'review-text', text: review.comment }) : null);

  // ---------- Окна и размытие страницы ----------

  const page = document.getElementById('page');
  let blurLayers = 0;

  function blurPage(on) {
    blurLayers += on ? 1 : -1;
    page.classList.toggle('blurred', blurLayers > 0);
  }

  const modalStack = [];

  /* Обычное окно: крестик справа в шапке, размытие страницы под ним.
     Размер окна у всех одинаковый (см. .modal в style.css). */
  CW.openModal = function (options) {
    const body = el('div', { class: 'modal-body' });
    const foot = el('div', { class: 'modal-foot' });
    const closeBtn = el('button', { class: 'modal-close', type: 'button', 'aria-label': 'Закрыть', text: '×' });
    const win = el('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true' },
      el('div', { class: 'modal-head' },
        el('div', { class: 'modal-title', text: options.title }),
        closeBtn),
      body, foot);
    const overlay = el('div', { class: 'overlay' }, win);

    function close() {
      if (!overlay.isConnected) return;
      overlay.remove();
      modalStack.splice(modalStack.indexOf(handle), 1);
      blurPage(false);
      if (options.onClose) options.onClose();
    }
    const handle = { body, foot, close, setTitle: (t) => { win.querySelector('.modal-title').textContent = t; } };

    closeBtn.addEventListener('click', close);
    document.body.append(overlay);
    modalStack.push(handle);
    blurPage(true);
    return handle;
  };

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && modalStack.length) modalStack[modalStack.length - 1].close();
  });

  /* Окно, которое пропадает, когда курсор уходит с него (окно комнаты 1.2ПанКом).
     Размещается так, чтобы закрывать панель, из которой оно открыто:
     курсор в момент открытия оказывается внутри окна. */
  CW.openPopup = function (content, anchor, onClose) {
    const width = Math.min(480, window.innerWidth - 24);
    const height = Math.min(560, window.innerHeight - 24);
    const rect = anchor.getBoundingClientRect();
    const left = Math.max(12, Math.min(rect.left + rect.width / 2 - width / 2, window.innerWidth - width - 12));
    const top = Math.max(12, Math.min(rect.top + rect.height / 2 - height / 2, window.innerHeight - height - 12));

    const win = el('div', { class: 'modal popup', style: `left:${left}px;top:${top}px;width:${width}px;height:${height}px` }, content);
    const handle = { close };

    // Окно закрывается, как только курсор оказался вне его. Проверка по движению
    // мыши по всему документу надёжнее одного события mouseleave.
    function onMove(event) {
      const box = win.getBoundingClientRect();
      const inside = event.clientX >= box.left && event.clientX <= box.right
        && event.clientY >= box.top && event.clientY <= box.bottom;
      if (!inside) close();
    }

    function close() {
      if (!win.isConnected) return;
      win.remove();
      document.removeEventListener('mousemove', onMove);
      modalStack.splice(modalStack.indexOf(handle), 1);
      blurPage(false);
      if (onClose) onClose();
    }
    win.addEventListener('mouseleave', close);
    document.addEventListener('mousemove', onMove);
    win.querySelector('.modal-close').addEventListener('click', close);

    document.body.append(win);
    modalStack.push(handle);
    blurPage(true);
    return handle;
  };

  CW.closeButton = () => el('button', { class: 'modal-close', type: 'button', 'aria-label': 'Закрыть', text: '×' });

  // Окно с сообщением и кнопкой
  CW.openMessage = function (title, text, buttonText) {
    const win = CW.openModal({ title });
    win.body.append(el('p', { text }));
    win.foot.append(el('button', { class: 'btn btn-wide', type: 'button', text: buttonText || 'ОК', onclick: win.close }));
    return win;
  };

  /* Проверка ФИО: две части («Фамилия Имя») или три («Фамилия Имя Отчество») через один пробел,
     без цифр и лишних знаков. Возвращает текст ошибки или пустую строку. Сервер проверяет так же. */
  CW.checkFullName = function (value) {
    const text = String(value || '').trim();
    if (!text) return '';
    if (/\d/.test(text)) return 'ФИО не должно содержать цифр';
    const words = text.split(' ');
    if (words.length < 2 || words.length > 3 || words.some((w) => w === '')) {
      return 'ФИО: введите Фамилию и Имя или Фамилию, Имя и Отчество, каждое слово отдельно, через один пробел';
    }
    const word = /^[\p{L}]+(?:[-'\u2019][\p{L}]+)*$/u;
    if (!words.every((w) => word.test(w))) return 'ФИО может содержать только буквы (внутри слова допустим дефис)';
    return '';
  };

  // ---------- Поле даты: ручной ввод и календарь с подсветкой занятых дней ----------

  const MONTHS = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
  const isoOf = (y, m, d) => y + '-' + CW.pad(m) + '-' + CW.pad(d);
  const ruOf = (iso) => (iso ? iso.slice(8, 10) + '.' + iso.slice(5, 7) + '.' + iso.slice(0, 4) : '');

  // «ДД.ММ.ГГГГ» -> «ГГГГ-ММ-ДД» или null, если такой даты не существует
  function isoFromRu(text) {
    const m = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(text.trim());
    if (!m) return null;
    const d = Number(m[1]);
    const mo = Number(m[2]);
    const y = Number(m[3]);
    const check = new Date(y, mo - 1, d);
    if (y < 1900 || check.getFullYear() !== y || check.getMonth() !== mo - 1 || check.getDate() !== d) return null;
    return isoOf(y, mo, d);
  }

  /* options.value - начальная дата (ГГГГ-ММ-ДД); options.min - самая ранняя допустимая дата;
     options.loadMarked(год, месяц) - функция, возвращающая ГГГГ-ММ-ДД дней, которые нужно выделить цветом.
     Дату можно ввести вручную (точки подставляются сами) или выбрать в календаре. */
  CW.dateField = function (options) {
    const input = el('input', { type: 'text', inputmode: 'numeric', placeholder: 'ДД.ММ.ГГГГ', maxlength: 10, autocomplete: 'off' });
    const button = el('button', { class: 'cal-btn', type: 'button', title: 'Открыть календарь', 'aria-label': 'Открыть календарь' });
    const ns = 'http://www.w3.org/2000/svg';
    const icon = document.createElementNS(ns, 'svg');
    icon.setAttribute('viewBox', '0 0 24 24');
    icon.setAttribute('width', '20');
    icon.setAttribute('height', '20');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('fill', 'currentColor');
    path.setAttribute('d', 'M7 2v2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2V2h-2v2H9V2H7zm-2 8h14v10H5V10z');
    icon.append(path);
    button.append(icon);
    const popup = el('div', { class: 'cal-pop', hidden: true });
    const wrap = el('div', { class: 'cal-wrap' }, el('div', { class: 'cal-row' }, input, button), popup);

    const listeners = [];
    let value = options.value || null;
    let viewYear;
    let viewMonth;
    let marked = new Set();
    let ticket = 0;
    let open = false;

    const today = new Date();
    const todayIso = isoOf(today.getFullYear(), today.getMonth() + 1, today.getDate());
    input.value = ruOf(value);

    function emit() { listeners.forEach((fn) => fn(value)); }

    function choose(iso) {
      if (options.min && iso < options.min) return false;
      value = iso;
      input.value = ruOf(iso);
      input.classList.remove('invalid');
      emit();
      return true;
    }

    function render() {
      const head = el('div', { class: 'cal-head' },
        el('button', { type: 'button', class: 'cal-nav', 'aria-label': 'Предыдущий месяц', text: '\u2039', onclick: () => shift(-1) }),
        el('div', { class: 'cal-title', text: MONTHS[viewMonth - 1] + ' ' + viewYear }),
        el('button', { type: 'button', class: 'cal-nav', 'aria-label': 'Следующий месяц', text: '\u203A', onclick: () => shift(1) }));
      const week = el('div', { class: 'cal-grid' }, ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'].map((d) => el('div', { class: 'cal-wd', text: d })));
      const offset = (new Date(viewYear, viewMonth - 1, 1).getDay() + 6) % 7;     // неделя начинается с понедельника
      const days = new Date(viewYear, viewMonth, 0).getDate();
      const cells = [];
      for (let i = 0; i < offset; i += 1) cells.push(el('div'));
      for (let d = 1; d <= days; d += 1) {
        const iso = isoOf(viewYear, viewMonth, d);
        const classes = ['cal-day'];
        if (marked.has(iso)) classes.push('marked');
        if (iso === todayIso) classes.push('today');
        if (iso === value) classes.push('sel');
        cells.push(el('button', {
          type: 'button',
          class: classes.join(' '),
          text: String(d),
          disabled: !!(options.min && iso < options.min),
          title: marked.has(iso) ? 'Есть брони' : null,
          onclick: () => { if (choose(iso)) close(); },
        }));
      }
      const grid = el('div', { class: 'cal-grid' }, cells);
      popup.replaceChildren(head, week, grid,
        options.loadMarked ? el('div', { class: 'cal-legend' }, el('span', { class: 'swatch cal-swatch' }), 'Даты, на которые есть брони') : null);
    }

    async function loadMarks() {
      if (!options.loadMarked) return;
      const mine = ++ticket;
      try {
        const days = await options.loadMarked(viewYear, viewMonth);
        if (mine !== ticket) return;
        marked = new Set(days);
      } catch (err) {
        marked = new Set();
      }
      if (open) render();
    }

    function shift(delta) {
      const next = new Date(viewYear, viewMonth - 1 + delta, 1);
      viewYear = next.getFullYear();
      viewMonth = next.getMonth() + 1;
      marked = new Set();
      render();
      loadMarks();
    }

    function show() {
      const base = value || todayIso;
      viewYear = Number(base.slice(0, 4));
      viewMonth = Number(base.slice(5, 7));
      open = true;
      popup.hidden = false;
      render();
      loadMarks();
      // Календарь раскрывается в потоке формы; прокручиваем окно, чтобы он был виден целиком
      popup.scrollIntoView({ block: 'nearest' });
    }
    function close() {
      open = false;
      popup.hidden = true;
    }

    button.addEventListener('click', (event) => {
      event.stopPropagation();
      if (open) close(); else show();
    });
    popup.addEventListener('click', (event) => event.stopPropagation());
    document.addEventListener('click', () => { if (open) close(); });
    wrap.addEventListener('keydown', (event) => { if (event.key === 'Escape' && open) { event.stopPropagation(); close(); } });

    // Ручной ввод: цифры сами складываются в «ДД.ММ.ГГГГ»
    input.addEventListener('input', () => {
      const digits = input.value.replace(/\D/g, '').slice(0, 8);
      let text = digits.slice(0, 2);
      if (digits.length > 2) text += '.' + digits.slice(2, 4);
      if (digits.length > 4) text += '.' + digits.slice(4);
      input.value = text;
      if (text.length === 10) {
        const iso = isoFromRu(text);
        if (iso && !(options.min && iso < options.min)) {
          if (iso !== value) choose(iso);
          input.classList.remove('invalid');
          if (open) show();
        } else {
          input.classList.add('invalid');
        }
      } else {
        input.classList.remove('invalid');
      }
    });
    // Неполная или недопустимая дата при выходе из поля заменяется последней верной
    input.addEventListener('blur', () => {
      const iso = isoFromRu(input.value);
      if (!iso || (options.min && iso < options.min)) input.value = ruOf(value);
      input.classList.remove('invalid');
    });

    return {
      el: wrap,
      get: () => value,
      set(iso) {
        value = iso;
        input.value = ruOf(iso);
        input.classList.remove('invalid');
        if (open) show();
      },
      onChange: (fn) => listeners.push(fn),
      // Перезагрузить выделенные дни (например, после смены комнаты)
      refreshMarks() { marked = new Set(); if (open) render(); loadMarks(); },
    };
  };

  // ---------- Поле времени: часы и минуты отдельно ----------

  CW.timePair = function (value) {
    const parts = String(value || '00:00').split(':');
    const hours = el('input', { type: 'number', min: 0, max: 23, step: 1, 'aria-label': 'Часы' });
    const minutes = el('input', { type: 'number', min: 0, max: 59, step: 1, 'aria-label': 'Минуты' });
    const listeners = [];

    function fix(input, max) {
      let n = parseInt(input.value, 10);
      if (Number.isNaN(n) || n < 0) n = 0;
      if (n > max) n = max;
      input.value = CW.pad(n);
    }
    function set(text) {
      const [h, m] = String(text).split(':');
      hours.value = h;
      minutes.value = m;
      fix(hours, 23);
      fix(minutes, 59);
    }
    function notify() { listeners.forEach((fn) => fn()); }
    hours.addEventListener('input', notify);
    minutes.addEventListener('input', notify);
    hours.addEventListener('change', () => { fix(hours, 23); notify(); });
    minutes.addEventListener('change', () => { fix(minutes, 59); notify(); });

    set(parts[0] + ':' + (parts[1] || '00'));
    return {
      el: el('div', { class: 'time-pair' }, hours, el('span', { text: ':' }), minutes),
      get: () => {
        fix(hours, 23);
        fix(minutes, 59);
        return hours.value + ':' + minutes.value;
      },
      set,
      onChange: (fn) => listeners.push(fn),
    };
  };

  // ---------- Вход и регистрация ----------

  function field(label, input) {
    return el('div', { class: 'field' }, el('label', { text: label }), input);
  }

  function showError(panel, message) {
    panel.textContent = message;
    panel.hidden = !message;
  }

  CW.setUser = function (user) {
    CW.user = user;
    renderHeader();
    startPolling();
    document.dispatchEvent(new CustomEvent('cw:auth'));
  };

  /* Окно ОСН.А (регистрация).
     options.phone - номер, который подставляется в поле телефона;
     options.forStaff = { institutionId, onCreated(данные) } - директор регистрирует пользователя
     для добавления сотрудником: вход в его аккаунт не выполняется, окно сообщает о созданной записи. */
  CW.openRegister = function (options) {
    options = options || {};
    const win = CW.openModal({ title: options.forStaff ? 'Регистрация пользователя' : 'Регистрация' });
    const login = el('input', { type: 'text', maxlength: 50, autocomplete: 'username' });
    const password = el('input', { type: 'password', autocomplete: 'new-password' });
    const password2 = el('input', { type: 'password', autocomplete: 'new-password' });
    const phone = el('input', { type: 'tel', maxlength: 20, placeholder: '+79991234567', autocomplete: 'tel' });
    const fullName = el('input', { type: 'text', maxlength: 150, autocomplete: 'name' });
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: 'Зарегистрироваться' });
    if (options.phone) phone.value = options.phone;

    win.body.append(
      field('Логин', login),
      field('Пароль', password),
      field('Повторите пароль', password2),
      field('Телефон', phone),
      field('Полное имя (необязательно)', fullName));
    win.foot.append(error, submit);

    async function send() {
      showError(error, '');
      if (!login.value.trim() || !password.value || !password2.value || !phone.value.trim()) {
        showError(error, 'Заполните логин, пароль, повтор пароля и телефон');
        return;
      }
      if (password.value !== password2.value) {
        showError(error, 'Пароли не совпадают');
        return;
      }
      const nameError = CW.checkFullName(fullName.value);
      if (nameError) {
        showError(error, nameError);
        return;
      }
      submit.disabled = true;
      try {
        const payload = {
          login: login.value, password: password.value, password2: password2.value,
          phone: phone.value, full_name: fullName.value,
        };
        if (options.forStaff) {
          const created = await CW.post('/api/staff/register', { ...payload, institution_id: options.forStaff.institutionId });
          win.close();
          options.forStaff.onCreated(created);
          return;
        }
        const data = await CW.post('/api/register', payload);
        win.close();
        await CW.refreshUser(data.user);
      } catch (err) {
        showError(error, err.message);
      } finally {
        submit.disabled = false;
      }
    }
    submit.addEventListener('click', send);
    win.body.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });
    login.focus();
  };

  // Окно ОСН.Б
  CW.openLogin = function () {
    const win = CW.openModal({ title: 'Вход' });
    const login = el('input', { type: 'text', maxlength: 50, autocomplete: 'username' });
    const password = el('input', { type: 'password', autocomplete: 'current-password' });
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: 'Войти' });

    win.body.append(field('Логин или телефон', login), field('Пароль', password));
    win.foot.append(error, submit);

    async function send() {
      showError(error, '');
      if (!login.value.trim() || !password.value) {
        showError(error, 'Введите логин или телефон и пароль');
        return;
      }
      submit.disabled = true;
      try {
        const data = await CW.post('/api/login', { login: login.value, password: password.value });
        win.close();
        await CW.refreshUser(data.user);
      } catch (err) {
        showError(error, err.message);
      } finally {
        submit.disabled = false;
      }
    }
    submit.addEventListener('click', send);
    win.body.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });
    login.focus();
  };

  // После входа берём с сервера полные данные клиента (телефон, имя)
  CW.refreshUser = async function (fallback) {
    try {
      const data = await CW.get('/api/me');
      CW.setUser(data.user);
    } catch (e) {
      CW.setUser(fallback || null);
    }
  };

  // ---------- Входящие запросы (ПодтвСотр и другие) ----------

  // Обработчики по виду запроса: CW.pollHandlers.staff = function (request) {...}
  CW.pollHandlers = {};
  const POLL_MS = 3000;
  const shownRequests = new Set();
  let pollTimer = null;

  async function pollOnce() {
    try {
      const data = await CW.get('/api/poll');
      if (typeof data.unread === 'number') CW.setUnread(data.unread);
      for (const request of data.requests) {
        const handler = CW.pollHandlers[request.kind];
        if (!handler || shownRequests.has(request.request_id)) continue;
        shownRequests.add(request.request_id);
        handler(request);
      }
    } catch (err) {
      if (err.status === 401) stopPolling();
    }
  }

  function stopPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = null;
  }

  function startPolling() {
    stopPolling();
    if (!CW.user) return;
    pollTimer = setInterval(pollOnce, POLL_MS);
    pollOnce();
  }

  // Окно ПодтвСотр: директор просит разрешить использовать данные учётной записи
  CW.pollHandlers.staff = function (request) {
    let answered = false;
    async function reply(accept) {
      if (answered) return;
      answered = true;
      try {
        await CW.post('/api/poll/answer', { request_id: request.request_id, accept });
      } catch (err) {
        CW.openMessage('Запрос недействителен', 'Время ожидания ответа вышло или директор отозвал запрос.');
      }
    }
    const win = CW.openModal({
      title: 'Запрос на регистрацию сотрудника',
      onClose: () => reply(false),   // крестик считаем отказом
    });
    win.body.append(el('p', {
      text: 'Директор ' + request.director_name + ', подал запрос на предоставление данных вашей '
        + 'учетной записи для персональной учетной записи сотрудника учреждения '
        + request.institution_name + '.',
    }));
    win.foot.append(el('div', { class: 'foot-row' },
      el('button', { class: 'btn', type: 'button', text: 'Предоставить', onclick: async () => { await reply(true); win.close(); } }),
      el('button', { class: 'btn btn-light', type: 'button', text: 'Отказать', onclick: win.close })));
  };

  // Страница сотрудника с нужной ролью. Возвращает id учреждения или null,
  // если пользователь не вошёл или у него другая роль (тогда он уходит на страницу 2).
  CW.guardRole = async function (role) {
    await CW.start();
    const content = document.getElementById('content');
    if (!CW.user) {
      CW.needLogin(content);
      return null;
    }
    const instId = Number(new URLSearchParams(location.search).get('institution_id'));
    try {
      const data = await CW.get('/api/my/role?institution_id=' + instId);
      if (data.role === role) return instId;
    } catch (err) { /* нет доступа */ }
    location.replace('/my.html');
    return null;
  };

  // Страницы, доступные только вошедшим: показываем приглашение войти
  CW.needLogin = function (content) {
    content.replaceChildren(
      el('p', { class: 'notice', text: 'Войдите в аккаунт, чтобы продолжить.' }),
      el('button', { class: 'btn', type: 'button', text: 'Войти', onclick: CW.openLogin }));
    document.addEventListener('cw:auth', () => location.reload(), { once: true });
  };

  // ---------- Уведомления ----------

  // Плоский значок колокольчика (одноцветный, цвет берётся от кнопки)
  function bellIcon() {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '22');
    svg.setAttribute('height', '22');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('fill', 'currentColor');
    path.setAttribute('d', 'M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z');
    svg.append(path);
    return svg;
  }

  CW.unread = 0;
  // Кружок с числом непросмотренных уведомлений; при нуле не показывается
  CW.setUnread = function (count) {
    CW.unread = count;
    const badge = document.getElementById('bell-badge');
    if (!badge) return;
    badge.textContent = count > 99 ? '99+' : String(count);
    badge.hidden = count <= 0;
  };

  // Окно с текстом одного уведомления (название по центру шапки, строки сообщения в теле).
  // onClose вызывается при закрытии окна.
  function showNotification(note, onClose) {
    const win = CW.openModal({ title: note.title, onClose });
    win.body.append(
      ...String(note.message).split('\n').map((line) => el('div', { class: 'note-line', text: line })),
      el('div', { class: 'muted', style: 'margin-top:12px', text: 'Отправлено: ' + CW.fmtDateTime(note.created_at) }));
    // Запрос брони, на который ещё не ответили: локальный администратор отвечает прямо здесь
    if (note.kind === 'booking_request' && note.booking_status === 'создана') addRequestButtons(win, note);
  }

  function addRequestButtons(win, note) {
    const done = el('div', { class: 'ok-panel', hidden: true });
    const error = el('div', { class: 'error-panel', hidden: true });
    const yes = el('button', { class: 'btn', type: 'button', text: 'Подтвердить бронь' });
    const no = el('button', { class: 'btn btn-light', type: 'button', text: 'Отменить бронь' });
    const row = el('div', { class: 'foot-row' }, yes, no);
    win.foot.append(done, error, row);

    function finish(text) {
      row.hidden = true;
      error.hidden = true;
      done.textContent = text;
      done.hidden = false;
    }
    function lock(on) {
      yes.disabled = on;
      no.disabled = on;
    }

    // «Подтвердить»: бронь активируется (клиент с учётной записью получает просьбу подтвердить её)
    yes.addEventListener('click', async () => {
      lock(true);
      error.hidden = true;
      try {
        const result = await CW.post('/api/booking/activate', { booking_id: note.booking_id });
        finish(result.mode === 'direct'
          ? 'Бронь подтверждена и активна.'
          : 'Бронь подтверждена. Клиенту отправлено уведомление с просьбой подтвердить её.');
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
        lock(false);
      }
    });

    // «Отменить»: после подтверждения бронь отменяется, время освобождается
    no.addEventListener('click', () => {
      const sure = CW.openModal({ title: 'Отмена запроса брони' });
      const fail = el('div', { class: 'error-panel', hidden: true });
      sure.body.append(
        el('p', { text: 'Отменить этот запрос брони?' }),
        el('p', { class: 'muted', text: note.has_account
          ? 'Клиент получит уведомление об отмене. Это время станет доступно для других броней.'
          : 'Это время станет доступно для других броней.' }));
      sure.foot.append(fail, el('div', { class: 'foot-row' },
        el('button', {
          class: 'btn', type: 'button', text: 'Да, отменить',
          onclick: async () => {
            try {
              await CW.post('/api/booking/cancel', { booking_id: note.booking_id });
              sure.close();
              finish('Запрос брони отменён.');
            } catch (err) {
              fail.textContent = err.message;
              fail.hidden = false;
            }
          },
        }),
        el('button', { class: 'btn btn-light', type: 'button', text: 'Нет', onclick: sure.close })));
    });
  }

  // Окно БрПодтвКл. Открывается из уведомления: бронь можно подтвердить или отменить.
  // Крестик просто закрывает окно: уведомление остаётся в списке до ответа.
  CW.openBookingConfirm = function (note, onAnswered) {
    const win = CW.openModal({ title: 'Подтвердите бронь' });
    const error = el('div', { class: 'error-panel', hidden: true });
    const yes = el('button', { class: 'btn', type: 'button', text: 'Подтвердить' });
    const no = el('button', { class: 'btn btn-light', type: 'button', text: 'Отменить бронь' });
    const line = (label, value) => el('div', { class: 'detail-line' }, el('span', { class: 'muted', text: label }), el('span', { text: value }));

    win.body.append(
      el('p', { text: 'Я ознакомился с выбранными мной данными комнат и тарифа, время брони указано корректно.' }),
      el('div', { class: 'panel info-box' },
        line('Учреждение', note.institution_name),
        line('Комната', note.room_name + ' №' + note.room_number),
        line('Итоговая цена', CW.fmtMoney(note.total_price)),
        line('Время брони', CW.fmtRange(note.start_time, note.end_time)),
        line('Телефон (для подтверждения вашей личности)', note.phone)));
    win.foot.append(error, el('div', { class: 'foot-row' }, yes, no));

    async function reply(accept) {
      yes.disabled = true;
      no.disabled = true;
      error.hidden = true;
      try {
        await CW.post('/api/notifications/answer', { notification_id: note.notification_id, accept });
        win.close();
        onAnswered();
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
        if (err.status === 404 || err.status === 409) {
          // Бронь уже изменилась: ответ невозможен, убираем кнопки и обновляем список
          onAnswered();
          return;
        }
        yes.disabled = false;
        no.disabled = false;
      }
    }
    yes.addEventListener('click', () => reply(true));
    no.addEventListener('click', () => reply(false));
  };

  // Окно отзыва: оценка от 1 до 5 и текст. Используется на странице учреждения и из уведомления.
  CW.openReviewForm = function (options) {
    const win = CW.openModal({ title: 'Отзыв об учреждении' });
    let rating = 0;
    const buttons = [1, 2, 3, 4, 5].map((n) => el('button', {
      class: 'rate-btn',
      type: 'button',
      text: String(n),
      onclick: () => {
        rating = n;
        buttons.forEach((b, i) => b.classList.toggle('on', i + 1 === n));
      },
    }));
    const comment = el('textarea', { maxlength: 2000, rows: 6 });
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: 'Отправить отзыв' });

    if (options.institutionName) {
      win.body.append(el('p', { class: 'muted', text: options.institutionName }));
    }
    win.body.append(
      el('div', { class: 'field' }, el('label', { text: 'Оценка' }), el('div', { class: 'rate-row' }, buttons)),
      el('div', { class: 'field' }, el('label', { text: 'Комментарий (необязательно)' }), comment));
    win.foot.append(error, submit);

    submit.addEventListener('click', async () => {
      error.hidden = true;
      if (!rating) {
        error.textContent = 'Выберите оценку от 1 до 5';
        error.hidden = false;
        return;
      }
      submit.disabled = true;
      try {
        await CW.post('/api/reviews', { institution_id: options.institutionId, rating, comment: comment.value });
        win.close();
        if (options.onSent) options.onSent();
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
        submit.disabled = false;
      }
    });
  };

  CW.openNotifications = async function () {
    const win = CW.openModal({ title: 'Уведомления' });
    const list = el('div', { class: 'note-list' });
    win.body.append(list);
    let items = [];

    function draw() {
      CW.setUnread(items.length);
      list.replaceChildren(...(items.length
        ? items.map((item) => el('button', {
          class: 'note-item',
          type: 'button',
          onclick: () => openItem(item),
        },
        el('span', { class: 'note-title', text: item.title }),
        el('span', { class: 'muted', text: CW.fmtDateTime(item.created_at) })))
        : [el('div', { class: 'notice', text: 'Новых уведомлений нет.' })]));
    }

    async function reload() {
      try {
        items = (await CW.get('/api/notifications')).notifications;
        draw();
      } catch (err) {
        list.replaceChildren(el('div', { class: 'error-panel', text: err.message }));
      }
    }

    async function openItem(item) {
      let note;
      try {
        note = await CW.post('/api/notifications/open', { notification_id: item.notification_id });
      } catch (err) {
        CW.openMessage('Уведомление', err.message);
        reload();                       // оно могло потерять актуальность
        return;
      }
      note.notification_id = item.notification_id;
      // Если после этого уведомления в списке ничего не осталось, список закрывается вместе с ним
      const closeIfEmpty = () => { if (items.length === 0) win.close(); };
      const answered = async () => { await reload(); closeIfEmpty(); };
      if (note.kind === 'booking_confirm') {
        CW.openBookingConfirm(note, answered);
      } else if (note.kind === 'review') {
        CW.openReviewForm({ institutionId: note.institution_id, institutionName: note.institution_name, onSent: answered });
      } else {
        items = items.filter((x) => x.notification_id !== item.notification_id);
        draw();
        showNotification(note, closeIfEmpty);
      }
    }

    reload();
  };

  // ---------- Окно изменения данных пользователя ----------

  CW.openProfile = async function () {
    const win = CW.openModal({ title: 'Изменение данных пользователя' });
    const name = el('input', { type: 'text', maxlength: 150, autocomplete: 'name', placeholder: 'Фамилия Имя Отчество' });
    const phone = el('input', { type: 'tel', maxlength: 20, autocomplete: 'tel' });
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: 'Подтвердить' });
    const exit = el('button', { class: 'btn btn-light btn-wide', type: 'button', text: 'Выйти из аккаунта', style: 'margin-top:8px' });

    name.value = CW.user.full_name || '';
    phone.value = CW.user.phone || '';
    const initial = JSON.stringify([name.value, phone.value]);
    const refresh = () => { submit.disabled = JSON.stringify([name.value, phone.value]) === initial; };
    name.addEventListener('input', refresh);
    phone.addEventListener('input', refresh);
    refresh();

    win.body.append(
      el('div', { class: 'field' }, el('label', { text: 'Имя' }), name),
      el('div', { class: 'field' }, el('label', { text: 'Номер телефона' }), phone));
    win.foot.append(error, submit, exit);

    submit.addEventListener('click', async () => {
      showError(error, '');
      const nameError = CW.checkFullName(name.value);
      if (nameError) return showError(error, nameError);
      if (!phone.value.trim()) return showError(error, 'Укажите номер телефона');
      submit.disabled = true;
      try {
        await CW.post('/api/me/update', { full_name: name.value, phone: phone.value });
        win.close();
        await CW.refreshUser(CW.user);
      } catch (err) {
        showError(error, err.message);
        refresh();
      }
    });
    exit.addEventListener('click', async () => {
      win.close();
      await logout();
    });
    win.body.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !submit.disabled) submit.click(); });
  };

  // ---------- Шапка ОСН.ШАПКА ----------

  function renderHeader() {
    const header = document.getElementById('header');
    header.replaceChildren();
    header.className = 'header';
    header.append(el('a', { class: 'site-name', href: '/', text: 'coworking.local' }));

    const right = el('div', { class: 'header-right' });
    if (CW.user) {
      const badge = el('span', { class: 'badge', id: 'bell-badge', hidden: true });
      const bell = el('button', {
        class: 'btn btn-ghost icon-btn', type: 'button', title: 'Уведомления', 'aria-label': 'Уведомления',
        onclick: CW.openNotifications,
      }, bellIcon(), badge);
      right.append(
        bell,
        el('a', { class: 'btn btn-ghost', href: '/my_bookings.html', text: 'Мои брони' }),
        el('a', { class: 'btn btn-ghost', href: '/my.html', text: 'Моё пространство' }),
        el('button', { class: 'btn', type: 'button', text: CW.user.login, title: 'Изменить данные', onclick: CW.openProfile }));
      CW.setUnread(CW.unread);
    } else {
      right.append(
        el('button', { class: 'btn btn-ghost', type: 'button', text: 'Моё пространство', onclick: CW.openLogin }),
        el('button', { class: 'btn btn-ghost', type: 'button', text: 'Регистрация', onclick: CW.openRegister }),
        el('button', { class: 'btn', type: 'button', text: 'Вход', onclick: CW.openLogin }));
    }
    header.append(right);
  }

  async function logout() {
    try { await CW.post('/api/logout'); } catch (e) { /* выходим в любом случае */ }
    CW.unread = 0;
    CW.setUser(null);
  }

  // Запуск страницы: узнаём, вошёл ли пользователь, и рисуем шапку
  CW.start = async function () {
    try {
      const data = await CW.get('/api/me');
      CW.user = data.user;
    } catch (e) {
      CW.user = null;
    }
    renderHeader();
    startPolling();
    return CW.user;
  };
})();
