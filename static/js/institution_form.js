/* Окно 2Учр (создание и изменение учреждения) и поле выбора картинки с drag and drop. */
(function () {
  'use strict';

  const el = CW.el;
  const MAX_IMAGE = 5 * 1024 * 1024;
  const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];

  // Тип картинки определяем по первым байтам файла: имя и тип, которые сообщает браузер,
  // ненадёжны (при перетаскивании тип часто приходит пустым).
  async function detectImageType(file) {
    const head = new Uint8Array(await file.slice(0, 12).arrayBuffer());
    if (head[0] === 0xFF && head[1] === 0xD8 && head[2] === 0xFF) return 'image/jpeg';
    const png = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A];
    if (png.every((byte, i) => head[i] === byte)) return 'image/png';
    const text = (from, to) => String.fromCharCode(...head.slice(from, to));
    if (text(0, 4) === 'RIFF' && text(8, 12) === 'WEBP') return 'image/webp';
    return null;
  }

  // Картинка, перетащенная с другой страницы сайта, приходит не файлом, а ссылкой (или кодом <img>).
  function imageUrlFrom(transfer) {
    const list = (transfer.getData('text/uri-list') || '').split('\n').map((x) => x.trim()).find((x) => x && !x.startsWith('#'));
    if (list) return list;
    const html = transfer.getData('text/html');
    if (html) {
      const img = new DOMParser().parseFromString(html, 'text/html').querySelector('img');
      if (img && img.src) return img.src;
    }
    const plain = (transfer.getData('text/plain') || '').trim();
    return /^(https?:|data:image\/)/i.test(plain) ? plain : null;
  }

  // Пока открыто поле с картинкой, файл, брошенный мимо него, не должен открываться в браузере
  // вместо страницы. Обычное перетаскивание текста в поля ввода не затрагивается.
  let guardInstalled = false;
  function installDropGuard() {
    if (guardInstalled) return;
    guardInstalled = true;
    const hasFiles = (event) => event.dataTransfer && Array.from(event.dataTransfer.types || []).includes('Files');
    const isField = (event) => event.target && /^(INPUT|TEXTAREA)$/.test(event.target.tagName);
    window.addEventListener('dragover', (event) => { if (hasFiles(event) && !isField(event)) event.preventDefault(); });
    window.addEventListener('drop', (event) => { if (hasFiles(event) && !isField(event)) event.preventDefault(); });
  }

  /* Прямоугольное поле: картинку можно перетащить или выбрать из файлов по клику.
     Файл уходит на сервер только при вызове upload(), то есть при сохранении формы. */
  CW.imagePicker = function (currentName, onChange) {
    installDropGuard();
    const input = el('input', { type: 'file', accept: IMAGE_TYPES.join(','), hidden: true });
    const box = el('div', { class: 'dropzone', tabindex: 0, role: 'button' });
    const error = el('div', { class: 'error-panel', hidden: true, style: 'margin-top:8px' });
    let file = null;
    let mime = null;
    let previewUrl = null;

    function showPlaceholder() {
      box.replaceChildren('Перетащите изображение сюда или нажмите, чтобы выбрать файл');
    }
    function showImage(src) {
      box.replaceChildren(el('img', { src, alt: '' }));
    }
    function fail(message) {
      error.textContent = message;
      error.hidden = !message;
    }

    async function take(candidate) {
      fail('');
      if (!candidate) {
        fail('Перетащите файл изображения с компьютера или нажмите на поле, чтобы выбрать его');
        return;
      }
      if (candidate.size > MAX_IMAGE) return fail('Изображение больше 5 МБ');
      const detected = await detectImageType(candidate);
      if (!detected) return fail('Допустимы изображения JPG, PNG и WEBP');
      file = candidate;
      mime = detected;
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = URL.createObjectURL(candidate);
      showImage(previewUrl);
      if (onChange) onChange();
    }

    if (currentName) showImage('/uploads/' + encodeURIComponent(currentName));
    else showPlaceholder();

    box.addEventListener('click', () => input.click());
    box.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
    input.addEventListener('change', () => { take(input.files[0]); input.value = ''; });
    box.addEventListener('dragenter', (e) => { e.preventDefault(); box.classList.add('over'); });
    box.addEventListener('dragover', (e) => { e.preventDefault(); box.classList.add('over'); });
    box.addEventListener('dragleave', (e) => {
      // dragleave приходит и при переходе на вложенную картинку: гасим подсветку, только если курсор ушёл из поля
      if (!box.contains(e.relatedTarget)) box.classList.remove('over');
    });
    box.addEventListener('drop', async (e) => {
      e.preventDefault();
      box.classList.remove('over');
      const dropped = e.dataTransfer.files[0];
      if (dropped) return take(dropped);

      // Перетащили картинку со страницы: забираем её по ссылке прямо в браузере
      const url = imageUrlFrom(e.dataTransfer);
      if (!url) return take(null);
      fail('');
      try {
        const response = await fetch(url);
        if (!response.ok) throw new Error('bad status');
        const blob = await response.blob();
        return take(new File([blob], 'image', { type: blob.type }));
      } catch (err) {
        // Многие сайты не разрешают копировать свои картинки (политика CORS): тогда нужен файл
        return fail('Не удалось забрать картинку с этого сайта. Сохраните её на компьютер и перетащите файл.');
      }
    });

    return {
      el: el('div', {}, box, input, error),
      hasNew: () => file !== null,
      // Отправляет выбранный файл на сервер с привязкой к бизнес-сущности и возвращает его имя (или null)
      async upload(context) {
        if (!file) return null;
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = () => reject(new Error('Не удалось прочитать файл'));
          reader.readAsDataURL(file);
        });
        // В заголовок data-адреса ставим тип, найденный по содержимому, а не пустой тип от браузера
        const data = dataUrl.replace(/^data:[^;,]*/, 'data:' + mime);
        const payload = Object.assign({ data }, context || {});
        const result = await CW.post('/api/upload', payload);
        return result.file;
      },
    };
  };

  /* options.institution - данные для изменения (без него окно создаёт новое учреждение).
     options.onSaved(institution_id) вызывается после успешного сохранения. */
  CW.openInstitutionForm = function (options) {
    const inst = options.institution || null;
    const win = CW.openModal({ title: inst ? 'Изменить данные учреждения' : 'Новое учреждение' });

    const name = el('input', { type: 'text', maxlength: 100 });
    const city = el('input', { type: 'text', maxlength: 60 });
    const address = el('input', { type: 'text', maxlength: 150 });
    const phone = el('input', { type: 'tel', maxlength: 20, placeholder: '+74951234567' });
    const email = el('input', { type: 'email', maxlength: 100 });
    const opening = CW.timePair(inst ? inst.opening_time : '09:00');
    const closing = CW.timePair(inst ? inst.closing_time : '21:00');
    const picker = CW.imagePicker(inst ? inst.photo : null, refresh);
    const checks = CW.AMENITIES.map(([key, label]) => {
      const box = el('input', { type: 'checkbox' });
      box.checked = inst ? !!inst[key] : false;
      box.addEventListener('change', refresh);
      return { key, box, node: el('label', {}, box, label) };
    });
    const cityHint = el('div', { class: 'hint-panel', hidden: true });
    const cityList = el('div', { class: 'suggest-list', hidden: true });
    const error = el('div', { class: 'error-panel', hidden: true });
    const submit = el('button', { class: 'btn btn-wide', type: 'button', text: inst ? 'Изменить данные' : 'Создать учреждение' });

    if (inst) {
      name.value = inst.name;
      city.value = inst.city;
      address.value = inst.address;
      phone.value = inst.phone;
      email.value = inst.email;
    }

    const field = (label, ...nodes) => el('div', { class: 'field' }, el('label', { text: label }), ...nodes);
    win.body.append(
      field('Название учреждения', name),
      field('Город', el('div', { class: 'suggest-wrap' }, city, cityList), cityHint),
      field('Адрес учреждения', address),
      field('Телефон', phone),
      field('Почта', email),
      field('Время открытия', opening.el),
      field('Время закрытия', closing.el),
      field('Изображение учреждения', picker.el),
      field('Удобства', el('div', { class: 'checks' }, checks.map((c) => c.node))));
    win.foot.append(error, submit);

    // Подсказка города: когда ввод закончен, ищем в базе тот же или похожий город
    let suggestion = null;               // похожий город, на который пользователь ещё не ответил
    let cityCheck = Promise.resolve();

    function clearHint() {
      suggestion = null;
      cityHint.hidden = true;
      cityHint.replaceChildren();
    }

    async function checkCity() {
      clearHint();
      const typed = city.value.trim();
      if (!typed) return;
      let found;
      try {
        found = await CW.get('/api/city/suggest?q=' + encodeURIComponent(typed));
      } catch (err) {
        return;                          // подсказка не обязательна: без неё форма работает
      }
      if (typed !== city.value.trim() || !found.kind) return;   // за время запроса поле изменили

      if (found.kind === 'same') {
        // Тот же город в другой записи («москва» и «Москва»): берём написание из базы
        city.value = found.city;
        cityHint.replaceChildren('Город записан как «' + found.city + '»: такое написание уже есть в базе.');
        cityHint.hidden = false;
        refresh();
        return;
      }
      suggestion = found.city;
      cityHint.replaceChildren(
        el('div', { text: 'Возможно, вы имели в виду город «' + found.city + '»?' }),
        el('div', { class: 'foot-row', style: 'margin-top:8px' },
          el('button', {
            class: 'btn', type: 'button', text: 'Да, ' + found.city,
            onclick: () => { city.value = found.city; clearHint(); refresh(); },
          }),
          el('button', {
            class: 'btn btn-light', type: 'button', text: 'Нет, оставить «' + typed + '»',
            onclick: () => { clearHint(); },
          })));
      cityHint.hidden = false;
    }
    // Выпадающий список: пока пишем начало названия, показываем города существующих учреждений
    let searchTicket = 0;
    function hideCityList() {
      searchTicket += 1;
      cityList.hidden = true;
      cityList.replaceChildren();
    }
    async function searchCities() {
      const typed = city.value.trim();
      const mine = ++searchTicket;
      if (!typed) { hideCityList(); return; }
      let found;
      try {
        found = (await CW.get('/api/city/search?q=' + encodeURIComponent(typed))).cities;
      } catch (err) {
        hideCityList();
        return;
      }
      if (mine !== searchTicket) return;            // пока шёл запрос, текст изменился
      found = found.filter((name) => name !== typed);   // точное совпадение подсказывать не нужно
      if (!found.length) { cityList.hidden = true; return; }
      cityList.replaceChildren(
        el('div', { class: 'suggest-title', text: 'Найдено:' }),
        ...found.map((name) => el('button', {
          type: 'button',
          class: 'suggest-item',
          text: name,
          // не даём полю потерять фокус до выбора, иначе список исчезнет раньше клика
          onmousedown: (event) => event.preventDefault(),
          onclick: () => {
            city.value = name;
            hideCityList();
            clearHint();
            refresh();
            city.focus();
          },
        })));
      cityList.hidden = false;
      cityList.scrollIntoView({ block: 'nearest' });
    }
    city.addEventListener('input', () => { clearHint(); searchCities(); });
    city.addEventListener('blur', () => setTimeout(hideCityList, 150));
    city.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !cityList.hidden) { e.stopPropagation(); hideCityList(); } });
    city.addEventListener('change', () => { cityCheck = checkCity(); });

    // При изменении данных кнопка активна, только если что-то действительно поменялось
    const snapshot = () => JSON.stringify([
      name.value, city.value, address.value, phone.value, email.value,
      opening.get(), closing.get(), checks.map((c) => c.box.checked), picker.hasNew()]);
    const initial = snapshot();
    function refresh() { if (inst) submit.disabled = snapshot() === initial; }
    for (const input of [name, city, address, phone, email]) input.addEventListener('input', refresh);
    opening.onChange(refresh);
    closing.onChange(refresh);
    refresh();

    submit.addEventListener('click', async () => {
      error.hidden = true;
      if (![name, city, address, phone, email].every((i) => i.value.trim())) {
        error.textContent = 'Заполните название, город, адрес, телефон и почту';
        error.hidden = false;
        return;
      }
      if (!email.value.includes('@')) {
        error.textContent = 'Почта должна содержать символ @';
        error.hidden = false;
        return;
      }
      submit.disabled = true;
      await cityCheck;
      if (suggestion) {
        error.textContent = 'Выберите вариант написания города: подставить «' + suggestion + '» или оставить свой';
        error.hidden = false;
        submit.disabled = false;
        return;
      }
      try {
        const photo = await picker.upload({ entity: 'institution', institution_id: inst ? inst.institution_id : null });
        const amenities = {};
        checks.forEach((c) => { amenities[c.key] = c.box.checked; });
        const result = await CW.post('/api/institution/save', {
          institution_id: inst ? inst.institution_id : null,
          name: name.value, city: city.value, address: address.value,
          phone: phone.value, email: email.value,
          opening: opening.get(), closing: closing.get(),
          photo, amenities,
        });
        win.close();
        if (options.onSaved) options.onSaved(result.institution_id);
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
        submit.disabled = false;
      }
    });
    name.focus();
  };
})();
