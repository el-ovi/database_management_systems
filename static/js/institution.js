/* Страница 1.2: учреждение. Основные данные, комнаты, удобства, контакты, отзывы. */
(async function () {
  'use strict';

  const el = CW.el;
  await CW.start();

  const content = document.getElementById('content');
  const instId = Number(new URLSearchParams(location.search).get('id'));
  if (!instId) {
    content.append(el('div', { class: 'error-panel', text: 'Не указано учреждение' }));
    return;
  }

  let info = null;
  const reviewActions = el('div', { class: 'block-actions' });
  const reviewList = el('div');

  // ---------- Блок "Основные данные" ----------
  function mainBlock() {
    const bookBtn = el('button', {
      class: 'btn',
      type: 'button',
      text: 'Бронь',
      onclick: () => CW.openBooking({ institution_id: info.institution_id, name: info.name }),
    });
    return el('div', { class: 'block' },
      el('div', { class: 'panel main-info' },
        el('div', { class: 'inst-photo' }, CW.photo(info.photo)),
        el('div', { class: 'inst-body' },
          el('div', { class: 'inst-name', text: info.name }),
          el('div', { text: 'Оценка: ' + CW.fmtRating(info.avg_rating) }),
          el('div', { text: info.city + ', ' + info.address }),
          el('div', { style: 'margin-top:12px' }, bookBtn))));
  }

  // ---------- Блок "Комнаты" ----------
  function roomWindow(room) {
    const closeBtn = CW.closeButton();
    return el('div', { class: 'modal-inner', style: 'display:flex;flex-direction:column;height:100%' },
      el('div', { class: 'room-photo' }, CW.photo(room.photo), closeBtn),
      el('div', { class: 'room-body', style: 'padding-bottom:14px' },
        el('div', { class: 'room-name', text: room.name }),
        el('div', { text: 'Вместимость: ' + room.capacity }),
        el('div', { text: 'Состояние: ' + CW.capitalize(room.status) }),
        el('div', { class: 'muted', style: 'margin-top:6px', text: 'Тарифы:' }),
        el('div', { class: 'popup-tariffs' },
          room.tariffs.length
            ? room.tariffs.map((t) => el('div', { text: t.name + ' - ' + CW.fmtPrice(t.price_per_hour) }))
            : el('div', { class: 'muted', text: 'Тарифы не заданы' }))));
  }

  function roomPanel(room) {
    const tariffs = el('div', { class: 'room-tariffs' }, room.tariffs.map((t) =>
      el('div', { text: t.name + ' - ' + CW.fmtPrice(t.price_per_hour) })));
    const dots = el('div', { class: 'room-dots', hidden: true, text: '...' });

    const panel = el('div', { class: 'panel room', tabindex: 0 },
      el('div', { class: 'room-photo' }, CW.photo(room.photo)),
      el('div', { class: 'room-body' },
        el('div', { class: 'room-name', text: room.name }),
        el('div', { text: 'Вместимость: ' + room.capacity }),
        el('div', { text: 'Состояние: ' + CW.capitalize(room.status) }),
        tariffs),
      dots);

    // Окно комнаты открывается при наведении (и по клику - для сенсорных экранов)
    let timer = null;
    let popup = null;
    function openWindow() {
      if (popup) return;
      popup = CW.openPopup(roomWindow(room), panel, () => { popup = null; });
    }
    panel.addEventListener('mouseenter', () => { timer = setTimeout(openWindow, 200); });
    panel.addEventListener('mouseleave', () => clearTimeout(timer));
    panel.addEventListener('click', openWindow);
    panel.addEventListener('keydown', (e) => { if (e.key === 'Enter') openWindow(); });

    // Если тарифы не поместились в панель, внизу ставим троеточие
    requestAnimationFrame(() => { dots.hidden = tariffs.scrollHeight <= tariffs.clientHeight; });
    return panel;
  }

  function roomsBlock(rooms) {
    return el('div', { class: 'block' },
      el('h2', { text: 'Комнаты' }),
      rooms.length
        ? el('div', { class: 'rooms' }, rooms.map(roomPanel))
        : el('div', { class: 'notice', text: 'В этом учреждении пока нет комнат.' }));
  }

  // ---------- Остальные блоки ----------
  const amenitiesBlock = () => el('div', { class: 'block' },
    el('h2', { text: 'Удобства' }), CW.amenityTable(info));

  const contactsBlock = () => el('div', { class: 'block' },
    el('h2', { text: 'Данные коворкинга' }),
    el('div', { class: 'two-col' },
      el('div', { class: 'panel info-box' },
        el('h3', { text: 'Контакты' }),
        el('div', { text: 'Почта: ' + info.email }),
        el('div', { text: 'Телефон: ' + info.phone }),
        el('div', { text: info.city + ', ' + info.address })),
      el('div', { class: 'panel info-box' },
        el('h3', { text: 'Время работы' }),
        el('div', { text: 'Открытие: ' + info.opening_time }),
        el('div', { text: 'Закрытие: ' + info.closing_time }))));

  // ---------- Блок "Отзывы" ----------
  function fillReviewActions() {
    reviewActions.replaceChildren();
    if (info.can_review) {
      reviewActions.append(el('button', { class: 'btn', type: 'button', text: 'Оставить отзыв', onclick: openReviewWindow }));
    }
    reviewActions.append(el('a', {
      class: 'btn btn-light',
      href: '/reviews.html?id=' + instId,
      text: 'Все отзывы',
    }));
  }

  async function loadReviews() {
    try {
      const data = await CW.get('/api/reviews?institution_id=' + instId + '&limit=3');
      reviewList.replaceChildren(...(data.reviews.length
        ? data.reviews.map(CW.reviewPanel)
        : [el('div', { class: 'notice', text: 'Отзывов пока нет.' })]));
    } catch (err) {
      reviewList.replaceChildren(el('div', { class: 'error-panel', text: err.message }));
    }
  }

  function openReviewWindow() {
    CW.openReviewForm({
      institutionId: instId,
      onSent: async () => {
        await refreshInfo();
        await loadReviews();
      },
    });
  }

  async function refreshInfo() {
    info = await CW.get('/api/institution?id=' + instId);
    fillReviewActions();
  }

  // ---------- Загрузка страницы ----------
  try {
    const [infoData, roomData] = await Promise.all([
      CW.get('/api/institution?id=' + instId),
      CW.get('/api/rooms?institution_id=' + instId),
    ]);
    info = infoData;
    document.title = info.name + ' - coworking.local';
    fillReviewActions();

    content.append(
      mainBlock(),
      roomsBlock(roomData.rooms),
      amenitiesBlock(),
      contactsBlock(),
      el('div', { class: 'block' },
        el('div', { class: 'block-head' }, el('h2', { text: 'Отзывы' }), reviewActions),
        reviewList));
    loadReviews();
  } catch (err) {
    content.append(el('div', { class: 'error-panel', text: err.message }));
    return;
  }

  // После входа или выхода обновляем возможность оставить отзыв
  document.addEventListener('cw:auth', () => { refreshInfo().catch(() => {}); });
})();
