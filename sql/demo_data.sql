-- Демо-данные для проверки интерфейса. Необязательный файл.
-- Запуск: pgAdmin -> правый клик по БД coworking -> Query Tool -> открыть файл -> F5.
-- Повторный запуск ничего не добавит.
--
-- Учётные записи (логин / пароль):
--   demo  / demo123   обычный клиент, у него есть завершённая бронь (может оставить отзыв)
--   anna  / anna123   директор обоих учреждений
--   olga  / olga123   локальный администратор «Точки сборки»
--   maria / maria123, igor / igor123   клиенты, оставившие отзывы (в конце файла они же получают роли сотрудников)

DO $$
DECLARE
    c_demo INT; c_anna INT; c_olga INT; c_maria INT; c_igor INT;
    i1 INT; i2 INT;
    r1 INT; r2 INT; r3 INT; r4 INT;
BEGIN
    IF EXISTS (SELECT 1 FROM client WHERE login = 'demo') THEN
        RAISE NOTICE 'Демо-данные уже загружены';
        RETURN;
    END IF;

    INSERT INTO client (login, phone, password_hash, last_name, first_name)
    VALUES ('demo', '+79990000001', crypt('demo123', gen_salt('bf')), 'Демидов', 'Пётр')
    RETURNING client_id INTO c_demo;
    INSERT INTO client (login, phone, password_hash, last_name, first_name)
    VALUES ('anna', '+79990000002', crypt('anna123', gen_salt('bf')), 'Смирнова', 'Анна')
    RETURNING client_id INTO c_anna;
    INSERT INTO client (login, phone, password_hash, last_name, first_name)
    VALUES ('olga', '+79990000003', crypt('olga123', gen_salt('bf')), 'Лебедева', 'Ольга')
    RETURNING client_id INTO c_olga;
    INSERT INTO client (login, phone, password_hash, last_name, first_name)
    VALUES ('maria', '+79990000004', crypt('maria123', gen_salt('bf')), 'Орлова', 'Мария')
    RETURNING client_id INTO c_maria;
    INSERT INTO client (login, phone, password_hash, last_name, first_name)
    VALUES ('igor', '+79990000005', crypt('igor123', gen_salt('bf')), NULL, NULL)
    RETURNING client_id INTO c_igor;

    -- Учреждение 1: Москва
    INSERT INTO institution (name, city, address, phone, email, opening_time, closing_time)
    VALUES ('Точка сборки', 'Москва', 'ул. Сретенка, 12', '+74950000001',
            'hello@tochka.example', '08:00', '22:00')
    RETURNING institution_id INTO i1;
    UPDATE amenity SET wifi = TRUE, coffee = TRUE, printer = TRUE, air_conditioning = TRUE
     WHERE institution_id = i1;

    INSERT INTO room (institution_id, number, name, capacity, status)
    VALUES (i1, 1, 'Переговорная Север', 6, 'свободна') RETURNING room_id INTO r1;
    INSERT INTO room (institution_id, number, name, capacity, status)
    VALUES (i1, 2, 'Тихая комната', 2, 'уборка') RETURNING room_id INTO r2;
    INSERT INTO room (institution_id, number, name, capacity, status)
    VALUES (i1, 3, 'Open space', 12, 'занята') RETURNING room_id INTO r3;

    INSERT INTO tariff (room_id, name, price_per_hour) VALUES
        (r1, 'Стандарт', 600), (r1, 'С проектором', 800), (r1, 'Командный', 950),
        (r1, 'Ночной', 400), (r1, 'Выходной', 700), (r1, 'Рабочий день', 4500),
        (r2, 'Стандарт', 350),
        (r3, 'Почасовой', 250), (r3, 'Дневной пропуск', 1500);

    -- Учреждение 2: Санкт-Петербург
    INSERT INTO institution (name, city, address, phone, email, opening_time, closing_time)
    VALUES ('Северный двор', 'Санкт-Петербург', 'Лиговский пр., 50', '+78120000002',
            'info@sever.example', '09:00', '21:00')
    RETURNING institution_id INTO i2;
    UPDATE amenity SET wifi = TRUE, cafeteria = TRUE, parking = TRUE WHERE institution_id = i2;
    INSERT INTO room (institution_id, number, name, capacity, status)
    VALUES (i2, 1, 'Кабинет 1', 4, 'свободна') RETURNING room_id INTO r4;
    INSERT INTO tariff (room_id, name, price_per_hour) VALUES (r4, 'Стандарт', 500);

    -- Сотрудники
    INSERT INTO employee (client_id, institution_id, role) VALUES
        (c_anna, i1, 'директор'),
        (c_anna, i2, 'директор'),
        (c_olga, i1, 'локальный администратор');

    -- Завершённая бронь вчера: даёт demo право оставить отзыв
    INSERT INTO booking (client_id, room_id, start_time, end_time, status, total_price,
                         paid_at, comment, contact_name, contact_phone)
    VALUES (c_demo, r1,
            date_trunc('day', now()) - interval '1 day' + interval '10 hours',
            date_trunc('day', now()) - interval '1 day' + interval '12 hours',
            'завершена', 1200,
            date_trunc('day', now()) - interval '1 day' + interval '10 hours',
            NULL, 'Пётр Демидов', '+79990000001');

    -- Бронь на завтра 12:00-14:00, чтобы увидеть занятый отрезок на шкале времени
    INSERT INTO booking (client_id, room_id, start_time, end_time, status, total_price,
                         paid_at, comment, contact_name, contact_phone)
    VALUES (c_maria, r1,
            date_trunc('day', now()) + interval '1 day' + interval '12 hours',
            date_trunc('day', now()) + interval '1 day' + interval '14 hours',
            'активна', 1200, NULL, NULL, 'Мария Орлова', '+79990000004');

    -- Отзывы (четыре, чтобы на странице учреждения показались три последних)
    INSERT INTO review (institution_id, client_id, rating, comment) VALUES
        (i1, c_maria, 5, 'Тихо, быстрый интернет, кофе бесплатный. Переговорная Север - лучшая в районе.'),
        (i1, c_olga, 4, 'Хорошее место, но по вечерам бывает шумно в open space.'),
        (i1, c_anna, 5, NULL),
        (i1, c_igor, 3, 'Нормально, хотелось бы больше розеток.'),
        (i2, c_maria, 4, 'Удобно добираться, есть парковка.');
END
$$;

-- Сотрудники «Точки сборки» для проверки страниц разных ролей.
-- Блок можно запускать повторно, лишние строки не добавятся.
--   igor  / igor123   системный администратор (страница комнат и тарифов)
--   maria / maria123  клининг
-- olga (локальный администратор) и anna (директор) создаются выше.
INSERT INTO employee (client_id, institution_id, role)
SELECT c.client_id, i.institution_id, v.role
  FROM (VALUES ('igor', 'системный администратор'),
               ('maria', 'клининг')) AS v(login, role)
  JOIN client c ON c.login = v.login
  JOIN institution i ON i.name = 'Точка сборки'
ON CONFLICT (client_id, institution_id) DO NOTHING;

-- Бухгалтер и оплаченные брони за последние дни, чтобы было что показать в отчётах.
--   boris / boris123  бухгалтер «Точки сборки»
-- Блок можно запускать повторно: если boris уже есть, ничего не добавится.
DO $$
DECLARE
    c_boris INT; c_demo INT; c_maria INT; i1 INT;
    r1 INT; r2 INT; r3 INT;
    day0 TIMESTAMP := date_trunc('day', now());
BEGIN
    IF EXISTS (SELECT 1 FROM client WHERE login = 'boris') THEN
        RAISE NOTICE 'Данные бухгалтера уже загружены';
        RETURN;
    END IF;
    SELECT institution_id INTO i1 FROM institution WHERE name = 'Точка сборки';
    SELECT client_id INTO c_demo FROM client WHERE login = 'demo';
    SELECT client_id INTO c_maria FROM client WHERE login = 'maria';
    IF i1 IS NULL OR c_demo IS NULL THEN
        RAISE NOTICE 'Сначала загрузите основные демо-данные выше';
        RETURN;
    END IF;
    SELECT room_id INTO r1 FROM room WHERE institution_id = i1 AND number = 1;
    SELECT room_id INTO r2 FROM room WHERE institution_id = i1 AND number = 2;
    SELECT room_id INTO r3 FROM room WHERE institution_id = i1 AND number = 3;

    INSERT INTO client (login, phone, password_hash, last_name, first_name)
    VALUES ('boris', '+79990000006', crypt('boris123', gen_salt('bf')), 'Ковалёв', 'Борис')
    RETURNING client_id INTO c_boris;
    INSERT INTO employee (client_id, institution_id, role) VALUES (c_boris, i1, 'бухгалтер');

    INSERT INTO booking (client_id, room_id, start_time, end_time, status, total_price,
                         paid_at, comment, contact_name, contact_phone)
    VALUES
        (c_demo,  r1, day0 - interval '2 days' + interval '9 hours',  day0 - interval '2 days' + interval '11 hours', 'завершена', 1200, day0 - interval '2 days' + interval '9 hours',  NULL, 'Пётр Демидов', '+79990000001'),
        (c_maria, r1, day0 - interval '3 days' + interval '14 hours', day0 - interval '3 days' + interval '15 hours', 'завершена', 600,  day0 - interval '3 days' + interval '14 hours', NULL, 'Мария Орлова', '+79990000004'),
        (c_demo,  r1, day0 - interval '4 days' + interval '10 hours', day0 - interval '4 days' + interval '13 hours', 'завершена', 1800, day0 - interval '4 days' + interval '10 hours', NULL, 'Пётр Демидов', '+79990000001'),
        (c_maria, r2, day0 - interval '2 days' + interval '16 hours', day0 - interval '2 days' + interval '18 hours', 'завершена', 700,  day0 - interval '2 days' + interval '16 hours', NULL, 'Мария Орлова', '+79990000004'),
        (NULL,    r2, day0 - interval '5 days' + interval '12 hours', day0 - interval '5 days' + interval '13 hours', 'завершена', 350,  day0 - interval '5 days' + interval '12 hours', NULL, 'Гость', '+79995550000'),
        (c_demo,  r3, day0 - interval '6 days' + interval '9 hours',  day0 - interval '6 days' + interval '17 hours', 'завершена', 2000, day0 - interval '6 days' + interval '9 hours',  NULL, 'Пётр Демидов', '+79990000001'),
        (c_maria, r3, day0 - interval '1 days' + interval '11 hours', day0 - interval '1 days' + interval '12 hours', 'отменена',  250,  NULL, NULL, 'Мария Орлова', '+79990000004');
END
$$;
