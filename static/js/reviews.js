/* Страница 1.2Отз: все отзывы об учреждении. */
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

  try {
    const [info, data] = await Promise.all([
      CW.get('/api/institution?id=' + instId),
      CW.get('/api/reviews?institution_id=' + instId),
    ]);
    document.title = 'Отзывы - ' + info.name;
    content.append(
      el('div', { class: 'block' },
        el('a', { class: 'btn btn-light', href: '/institution.html?id=' + instId, text: 'Вернуться к учреждению' })),
      el('h1', { class: 'title', text: 'Отзывы: ' + info.name }),
      data.reviews.length
        ? el('div', {}, data.reviews.map(CW.reviewPanel))
        : el('div', { class: 'notice', text: 'Отзывов пока нет.' }));
  } catch (err) {
    content.append(el('div', { class: 'error-panel', text: err.message }));
  }
})();
