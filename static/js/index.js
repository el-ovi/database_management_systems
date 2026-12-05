/* Страница 1: главная. Список учреждений выбранного города. */
(async function () {
  'use strict';

  const el = CW.el;
  await CW.start();

  const content = document.getElementById('content');
  const list = el('div');
  const cityButton = el('button', { class: 'city-btn', type: 'button' });
  let cityList = null;
  let city = '';

  function institutionPanel(item) {
    const bookBtn = el('button', {
      class: 'btn inst-book',
      type: 'button',
      text: 'Бронь',
      onclick: (event) => {
        event.stopPropagation();
        CW.openBooking({ institution_id: item.institution_id, name: item.name });
      },
    });

    const roomLine = item.room_name
      ? item.room_name + ' - ' + CW.fmtPrice(item.price_per_hour)
      : 'Комнат пока нет';

    return el('div', {
        class: 'panel inst',
        onclick: () => { location.href = '/institution.html?id=' + item.institution_id; },
      },
      el('div', { class: 'inst-photo' }, CW.photo(item.photo), bookBtn),
      el('div', { class: 'inst-body' },
        el('div', { class: 'inst-name', text: item.name }),
        el('div', { text: 'Оценка: ' + CW.fmtRating(item.avg_rating) }),
        el('div', { text: roomLine }),
        CW.amenityTable(item),
        el('div', { text: 'Адрес: ' + item.address })));
  }

  async function loadInstitutions() {
    cityButton.textContent = city + ' \u25BE';
    list.replaceChildren(el('div', { class: 'notice', text: 'Загрузка...' }));
    try {
      const data = await CW.get('/api/institutions?city=' + encodeURIComponent(city));
      if (data.institutions.length === 0) {
        list.replaceChildren(el('div', { class: 'notice', text: 'В этом городе пока нет коворкингов.' }));
        return;
      }
      list.replaceChildren(...data.institutions.map(institutionPanel));
    } catch (err) {
      list.replaceChildren(el('div', { class: 'error-panel', text: err.message }));
    }
  }

  function closeCityList() {
    if (cityList) {
      cityList.remove();
      cityList = null;
    }
  }

  function openCityList(cities) {
    closeCityList();
    cityList = el('div', { class: 'city-list', onclick: (event) => event.stopPropagation() }, cities.map((name) =>
      el('button', {
        type: 'button',
        class: name === city ? 'current' : '',
        text: name,
        onclick: () => {
          city = name;
          rememberCity(name);
          closeCityList();
          loadInstitutions();
        },
      })));
    cityButton.parentElement.append(cityList);
  }

  // Выбранный город запоминается в браузере, чтобы при возвращении на главную он остался прежним
  const CITY_KEY = 'cw_city';
  const rememberCity = (name) => { try { localStorage.setItem(CITY_KEY, name); } catch (e) { /* хранилище недоступно */ } };
  const savedCity = () => { try { return localStorage.getItem(CITY_KEY); } catch (e) { return null; } };

  let cities = [];
  try {
    const data = await CW.get('/api/cities');
    cities = data.cities;
    // Запомненный город используем, только если в нём ещё есть учреждения
    const saved = savedCity();
    city = saved && cities.includes(saved) ? saved : data.default;
  } catch (err) {
    content.append(el('div', { class: 'error-panel', text: err.message }));
    return;
  }

  cityButton.addEventListener('click', (event) => {
    event.stopPropagation();
    if (cityList) closeCityList();
    else openCityList(cities);
  });
  document.addEventListener('click', closeCityList);

  content.append(
    el('h1', { class: 'title' }, 'Коворкинги города ', el('span', { class: 'city-wrap' }, cityButton)),
    list);
  loadInstitutions();
})();
