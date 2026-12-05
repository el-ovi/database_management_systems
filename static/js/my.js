/* Страница 2: Владельцам и сотрудникам. Учреждения, где пользователь работает. */
(async function () {
  'use strict';

  const el = CW.el;
  await CW.start();

  const content = document.getElementById('content');
  if (!CW.user) {
    CW.needLogin(content);
    return;
  }

  // Страница для работы определяется ролью сотрудника
  const ROLE_PAGES = {
    'директор': 'director',
    'системный администратор': 'sysadmin',
    'локальный администратор': 'shift',
    'клининг': 'cleaning',
    'бухгалтер': 'accountant',
  };

  const list = el('div');

  // Окно удаления учреждения: действие необратимо, поэтому нужно подтверждение
  function openDelete(item) {
    const win = CW.openModal({ title: 'Удаление учреждения' });
    const error = el('div', { class: 'error-panel', hidden: true });
    win.body.append(
      el('p', { text: 'Удалить учреждение «' + item.name + '»?' }),
      el('p', { class: 'muted', text: 'Будут безвозвратно удалены его комнаты, тарифы, брони, отзывы и данные сотрудников. '
        + 'Удалить учреждение нельзя, пока в нём есть действующие брони.' }));
    win.foot.append(error, el('div', { class: 'foot-row' },
      el('button', {
        class: 'btn', type: 'button', text: 'Удалить',
        onclick: async () => {
          try {
            await CW.post('/api/institution/delete', { institution_id: item.institution_id });
            win.close();
            load();
          } catch (err) {
            error.textContent = err.message;
            error.hidden = false;
          }
        },
      }),
      el('button', { class: 'btn btn-light', type: 'button', text: 'Отмена', onclick: win.close })));
  }

  function panel(item) {
    const page = ROLE_PAGES[item.role];
    // Удалять учреждение может только его директор
    const remove = item.role === 'директор'
      ? el('button', {
        class: 'corner-btn',
        type: 'button',
        title: 'Удалить учреждение',
        'aria-label': 'Удалить учреждение',
        text: '×',
        onclick: (event) => {
          event.stopPropagation();
          openDelete(item);
        },
      })
      : null;
    return el('div', {
        class: 'panel inst my-inst',
        onclick: () => { location.href = '/' + page + '.html?institution_id=' + item.institution_id; },
      },
      remove,
      el('div', { class: 'inst-photo' }, CW.photo(item.photo)),
      el('div', { class: 'inst-body' },
        el('div', { class: 'inst-name', text: item.name }),
        el('div', { text: item.city }),
        el('div', { text: item.address }),
        el('div', { class: 'muted', text: 'Ваша роль: ' + item.role })));
  }

  async function load() {
    try {
      const data = await CW.get('/api/my/institutions');
      list.replaceChildren(
        ...data.institutions.map(panel),
        el('button', {
          class: 'add-tile',
          type: 'button',
          onclick: () => CW.openInstitutionForm({ onSaved: load }),
        }, el('span', { class: 'plus', text: '+' }), 'Создать учреждение'));
    } catch (err) {
      list.replaceChildren(el('div', { class: 'error-panel', text: err.message }));
    }
  }

  content.append(el('h1', { class: 'title', text: 'Владельцам и сотрудникам' }), list);
  load();
})();
