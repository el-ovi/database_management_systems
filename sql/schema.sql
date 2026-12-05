-- Coworking: схема базы данных (PostgreSQL 11+, кодировка UTF8), третья нормальная форма.
-- Файл можно запускать повторно: существующие объекты не пересоздаются.
-- Часть 1 создаёт таблицы в окончательном виде. Часть 2 приводит к нему базы,
-- созданные прошлыми версиями программы (на новой пустой базе она ничего не меняет).

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- ===================================================================================
-- ЧАСТЬ 1. СОЗДАНИЕ ТАБЛИЦ
-- ===================================================================================

-- Клиенты (учётные записи всех пользователей, в том числе сотрудников).
-- ФИО хранится тремя атомарными значениями: фамилия, имя, отчество (отчество не обязательно).
-- Имя либо не задано совсем, либо задано как «фамилия + имя» или «фамилия + имя + отчество».
CREATE TABLE IF NOT EXISTS client (
    client_id     SERIAL PRIMARY KEY,
    login         VARCHAR(50)  NOT NULL UNIQUE,
    phone         VARCHAR(20)  NOT NULL UNIQUE,
    password_hash TEXT         NOT NULL,
    last_name     VARCHAR(60),
    first_name    VARCHAR(60),
    patronymic    VARCHAR(60),
    CONSTRAINT client_name_parts CHECK (
        (first_name IS NULL OR last_name IS NOT NULL)
        AND (patronymic IS NULL OR first_name IS NOT NULL))
);

-- Учреждения (коворкинги)
CREATE TABLE IF NOT EXISTS institution (
    institution_id SERIAL PRIMARY KEY,
    name           VARCHAR(100) NOT NULL,
    city           VARCHAR(60)  NOT NULL,
    address        VARCHAR(150) NOT NULL,
    phone          VARCHAR(20)  NOT NULL,
    email          VARCHAR(100) NOT NULL,
    opening_time   TIME         NOT NULL,
    closing_time   TIME         NOT NULL,
    photo          VARCHAR(255)
);

-- Удобства: одна строка на учреждение
CREATE TABLE IF NOT EXISTS amenity (
    institution_id   INTEGER PRIMARY KEY
                     REFERENCES institution (institution_id) ON DELETE CASCADE,
    wifi             BOOLEAN NOT NULL DEFAULT FALSE,
    coffee           BOOLEAN NOT NULL DEFAULT FALSE,
    cafeteria        BOOLEAN NOT NULL DEFAULT FALSE,
    printer          BOOLEAN NOT NULL DEFAULT FALSE,
    parking          BOOLEAN NOT NULL DEFAULT FALSE,
    air_conditioning BOOLEAN NOT NULL DEFAULT FALSE
);

-- Комнаты. Удалённая комната (deleted_at) хранится для отчётов и имеет статус «занята».
-- Номер комнаты уникален в учреждении только среди неудалённых комнат (индекс uq_room_number_active
-- ниже), поэтому номер удалённой комнаты можно использовать снова.
CREATE TABLE IF NOT EXISTS room (
    room_id        SERIAL PRIMARY KEY,
    institution_id INTEGER      NOT NULL
                   REFERENCES institution (institution_id) ON DELETE CASCADE,
    number         INTEGER      NOT NULL,
    name           VARCHAR(100) NOT NULL,
    capacity       INTEGER      NOT NULL CHECK (capacity > 0),
    photo          VARCHAR(255),
    status         VARCHAR(20)  NOT NULL DEFAULT 'свободна'
                   CHECK (status IN ('свободна', 'занята', 'уборка')),
    deleted_at     TIMESTAMP
);

-- Тарифы комнаты (у комнаты их может быть несколько)
CREATE TABLE IF NOT EXISTS tariff (
    tariff_id      SERIAL PRIMARY KEY,
    room_id        INTEGER       NOT NULL
                   REFERENCES room (room_id) ON DELETE CASCADE,
    name           VARCHAR(100)  NOT NULL,
    price_per_hour NUMERIC(10,2) NOT NULL CHECK (price_per_hour >= 0)
);

-- Сотрудники: связь клиента с учреждением и его роль
CREATE TABLE IF NOT EXISTS employee (
    employee_id    SERIAL PRIMARY KEY,
    client_id      INTEGER     NOT NULL
                   REFERENCES client (client_id) ON DELETE CASCADE,
    institution_id INTEGER     NOT NULL
                   REFERENCES institution (institution_id) ON DELETE CASCADE,
    role           VARCHAR(30) NOT NULL
                   CHECK (role IN ('директор', 'системный администратор',
                                   'локальный администратор', 'клининг',
                                   'бухгалтер')),
    UNIQUE (client_id, institution_id)
);

-- Брони. client_id пустой, если бронь оформил администратор для клиента без учётной записи.
-- total_price - цена, с которой согласились при бронировании (тариф потом могут изменить),
-- contact_name и contact_phone - контакты именно этой брони, они могут отличаться от данных клиента.
CREATE TABLE IF NOT EXISTS booking (
    booking_id    SERIAL PRIMARY KEY,
    client_id     INTEGER
                  REFERENCES client (client_id) ON DELETE SET NULL,
    room_id       INTEGER       NOT NULL
                  REFERENCES room (room_id),
    start_time    TIMESTAMP     NOT NULL,
    end_time      TIMESTAMP     NOT NULL,
    status        VARCHAR(20)   NOT NULL DEFAULT 'создана'
                  CONSTRAINT booking_status_valid
                  CHECK (status IN ('создана', 'активна', 'в процессе', 'завершена', 'отменена')),
    total_price   NUMERIC(12,2) NOT NULL CHECK (total_price >= 0),
    paid_at       TIMESTAMP,
    comment       TEXT,
    contact_name  VARCHAR(150),
    contact_phone VARCHAR(20)   NOT NULL,
    CHECK (end_time > start_time),
    -- К каждой брони добавляется 15 минут на уборку: следующая бронь той же комнаты
    -- не может начаться раньше end_time + 15 минут. Число 15 должно совпадать
    -- с CLEANING_MINUTES в config.py. Отменённые брони время не занимают.
    CONSTRAINT booking_no_overlap EXCLUDE USING gist (
        room_id WITH =,
        tsrange(start_time, end_time + interval '15 minutes') WITH &&
    ) WHERE (status <> 'отменена')
);

CREATE INDEX IF NOT EXISTS idx_booking_room_time ON booking (room_id, start_time);
CREATE INDEX IF NOT EXISTS idx_booking_client ON booking (client_id);
CREATE INDEX IF NOT EXISTS idx_room_institution ON room (institution_id);
CREATE INDEX IF NOT EXISTS idx_tariff_room ON tariff (room_id);

-- Отзывы: один клиент оставляет один отзыв на учреждение
CREATE TABLE IF NOT EXISTS review (
    review_id      SERIAL PRIMARY KEY,
    institution_id INTEGER  NOT NULL
                   REFERENCES institution (institution_id) ON DELETE CASCADE,
    client_id      INTEGER  NOT NULL
                   REFERENCES client (client_id) ON DELETE CASCADE,
    rating         SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment        TEXT,
    UNIQUE (institution_id, client_id)
);

CREATE INDEX IF NOT EXISTS idx_review_institution ON review (institution_id);

-- Уведомления. Текст уведомления в таблице не хранится: он собирается программой из вида
-- уведомления и ссылок на бронь или учреждение, поэтому названия, время и контакты
-- существуют только в своих таблицах. Исключения - данные, которых больше нет нигде:
-- роль сотрудника в уведомлении об изменении состава и название удалённого учреждения.
--   booking_request, booking_cancelled_by_client - для локальных администраторов;
--   booking_confirm, booking_cancelled_by_admin, booking_expired, review - для клиента;
--   cleaning_needed - сотрудникам клининга (комната требует уборки);
--   staff_added, staff_removed - сотруднику; institution_deleted - сотрудникам удалённого учреждения.
-- Список показывает непросмотренные (viewed_at пуст); created_at - момент отправки системой.
-- booking_confirm и review остаются в списке, пока на них не ответят.
CREATE TABLE IF NOT EXISTS notification (
    notification_id  SERIAL PRIMARY KEY,
    client_id        INTEGER      NOT NULL
                     REFERENCES client (client_id) ON DELETE CASCADE,
    kind             VARCHAR(30)  NOT NULL
                     CONSTRAINT notification_kind_valid CHECK (kind IN (
                         'booking_request', 'booking_confirm', 'booking_cancelled_by_client',
                         'booking_cancelled_by_admin', 'booking_expired', 'review',
                         'cleaning_needed', 'staff_added', 'staff_removed', 'institution_deleted')),
    booking_id       INTEGER
                     REFERENCES booking (booking_id) ON DELETE CASCADE,
    institution_id   INTEGER
                     REFERENCES institution (institution_id) ON DELETE CASCADE,
    role             VARCHAR(30),
    institution_name VARCHAR(100),
    created_at       TIMESTAMP    NOT NULL,
    viewed_at        TIMESTAMP,
    CONSTRAINT notification_subject CHECK (
        (kind IN ('booking_request', 'booking_confirm', 'booking_cancelled_by_client',
                  'booking_cancelled_by_admin', 'booking_expired', 'review', 'cleaning_needed')
            AND booking_id IS NOT NULL AND institution_id IS NULL
            AND role IS NULL AND institution_name IS NULL)
        OR (kind IN ('staff_added', 'staff_removed')
            AND institution_id IS NOT NULL AND role IS NOT NULL
            AND booking_id IS NULL AND institution_name IS NULL)
        OR (kind = 'institution_deleted'
            AND institution_name IS NOT NULL
            AND booking_id IS NULL AND institution_id IS NULL AND role IS NULL))
);

-- Триггер: при создании учреждения сразу заводится строка удобств (все значения FALSE)
CREATE OR REPLACE FUNCTION create_amenity_row() RETURNS trigger AS $$
BEGIN
    INSERT INTO amenity (institution_id) VALUES (NEW.institution_id);
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_institution_amenity ON institution;
CREATE TRIGGER trg_institution_amenity
    AFTER INSERT ON institution
    FOR EACH ROW EXECUTE FUNCTION create_amenity_row();

-- Триггер: удалённую комнату бронировать нельзя (запись о ней хранится для отчётов)
CREATE OR REPLACE FUNCTION forbid_deleted_room_booking() RETURNS trigger AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM room
                WHERE room_id = NEW.room_id AND deleted_at IS NOT NULL) THEN
        RAISE EXCEPTION 'Комната удалена, бронирование невозможно';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_booking_deleted_room ON booking;
CREATE TRIGGER trg_booking_deleted_room
    BEFORE INSERT ON booking
    FOR EACH ROW EXECUTE FUNCTION forbid_deleted_room_booking();

-- Средняя оценка не хранится в таблице (она вычисляется из отзывов), поэтому для удобства
-- запросов вынесена в представление. У учреждения без отзывов строки нет: LEFT JOIN даст NULL.
CREATE OR REPLACE VIEW institution_rating AS
SELECT institution_id,
       ROUND(AVG(rating)::numeric, 1) AS avg_rating,
       COUNT(*)                       AS review_count
  FROM review
 GROUP BY institution_id;

-- ===================================================================================
-- ЧАСТЬ 2. ПРИВЕДЕНИЕ БАЗ, СОЗДАННЫХ ПРОШЛЫМИ ВЕРСИЯМИ
-- ===================================================================================

-- Рейтинг больше не хранится в учреждении (он вычисляется из отзывов)
DROP TRIGGER IF EXISTS trg_review_rating ON review;
DROP FUNCTION IF EXISTS refresh_avg_rating();
ALTER TABLE institution DROP COLUMN IF EXISTS avg_rating;
ALTER TABLE room ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP;

-- Пересечение броней с учётом 15 минут на уборку: старое ограничение заменяется новым
DO $$
DECLARE
    old_constraint RECORD;
BEGIN
    FOR old_constraint IN
        SELECT conname FROM pg_constraint
         WHERE conrelid = 'booking'::regclass AND contype = 'x' AND conname <> 'booking_no_overlap'
    LOOP
        EXECUTE format('ALTER TABLE booking DROP CONSTRAINT %I', old_constraint.conname);
    END LOOP;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'booking'::regclass AND conname = 'booking_no_overlap') THEN
        BEGIN
            ALTER TABLE booking ADD CONSTRAINT booking_no_overlap EXCLUDE USING gist (
                room_id WITH =,
                tsrange(start_time, end_time + interval '15 minutes') WITH &&
            ) WHERE (status <> 'отменена');
        EXCEPTION WHEN exclusion_violation THEN
            RAISE EXCEPTION 'В таблице booking есть брони одной комнаты, между которыми меньше 15 минут на уборку. Отмените или удалите лишние брони и запустите программу снова.';
        END;
    END IF;
END
$$;

-- Статус брони «в процессе»: список допустимых статусов обновляется, а оплаченные брони,
-- которые идут прямо сейчас (комната занята), получают новый статус
DO $$
DECLARE
    old_check RECORD;
BEGIN
    FOR old_check IN
        SELECT conname FROM pg_constraint
         WHERE conrelid = 'booking'::regclass AND contype = 'c'
           AND pg_get_constraintdef(oid) LIKE '%status%' AND conname <> 'booking_status_valid'
    LOOP
        EXECUTE format('ALTER TABLE booking DROP CONSTRAINT %I', old_check.conname);
    END LOOP;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'booking'::regclass AND conname = 'booking_status_valid') THEN
        ALTER TABLE booking ADD CONSTRAINT booking_status_valid
            CHECK (status IN ('создана', 'активна', 'в процессе', 'завершена', 'отменена'));
        UPDATE booking b SET status = 'в процессе'
          FROM room r
         WHERE r.room_id = b.room_id AND r.status = 'занята' AND r.deleted_at IS NULL
           AND b.status = 'завершена' AND b.end_time > localtimestamp;
    END IF;
END
$$;

-- 1НФ: ФИО раньше хранилось одним значением full_name. Переносим в фамилию, имя и отчество:
-- первое слово - фамилия, второе - имя, остальные слова - отчество.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema() AND table_name = 'client' AND column_name = 'full_name') THEN
        ALTER TABLE client ADD COLUMN IF NOT EXISTS last_name  VARCHAR(60);
        ALTER TABLE client ADD COLUMN IF NOT EXISTS first_name VARCHAR(60);
        ALTER TABLE client ADD COLUMN IF NOT EXISTS patronymic VARCHAR(60);
        UPDATE client
           SET last_name  = left((regexp_split_to_array(btrim(full_name), '\s+'))[1], 60),
               first_name = left((regexp_split_to_array(btrim(full_name), '\s+'))[2], 60),
               patronymic = left(NULLIF(array_to_string((regexp_split_to_array(btrim(full_name), '\s+'))[3:], ' '), ''), 60)
         WHERE full_name IS NOT NULL AND btrim(full_name) <> '';
        ALTER TABLE client DROP COLUMN full_name;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'client'::regclass AND conname = 'client_name_parts') THEN
        ALTER TABLE client ADD CONSTRAINT client_name_parts CHECK (
            (first_name IS NULL OR last_name IS NOT NULL)
            AND (patronymic IS NULL OR first_name IS NOT NULL));
    END IF;
END
$$;

-- 1НФ и 3НФ: текст уведомлений (title, message) дублировал данные брони, комнаты, учреждения
-- и клиента и содержал несколько значений в одной ячейке. Теперь он собирается программой
-- из вида уведомления и ссылок. Старые обычные уведомления со свободным текстом перевести
-- в новую структуру нельзя, поэтому они удаляются; запросы подтверждения брони и просьбы
-- оценить визит (у них есть ссылка на бронь) сохраняются.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema() AND table_name = 'notification' AND column_name = 'title') THEN
        IF EXISTS (SELECT 1 FROM information_schema.columns
                    WHERE table_schema = current_schema() AND table_name = 'notification' AND column_name = 'kind') THEN
            DELETE FROM notification WHERE kind = 'info';
        ELSE
            DELETE FROM notification;
        END IF;

        ALTER TABLE notification DROP CONSTRAINT IF EXISTS notification_booking_link;
        ALTER TABLE notification DROP CONSTRAINT IF EXISTS notification_kind_valid;
        ALTER TABLE notification ADD COLUMN IF NOT EXISTS kind VARCHAR(30);
        ALTER TABLE notification ALTER COLUMN kind TYPE VARCHAR(30);
        ALTER TABLE notification ALTER COLUMN kind SET NOT NULL;
        ALTER TABLE notification ALTER COLUMN kind DROP DEFAULT;
        ALTER TABLE notification ADD COLUMN IF NOT EXISTS booking_id INTEGER
            REFERENCES booking (booking_id) ON DELETE CASCADE;
        ALTER TABLE notification ADD COLUMN IF NOT EXISTS institution_id INTEGER
            REFERENCES institution (institution_id) ON DELETE CASCADE;
        ALTER TABLE notification ADD COLUMN IF NOT EXISTS role VARCHAR(30);
        ALTER TABLE notification ADD COLUMN IF NOT EXISTS institution_name VARCHAR(100);
        ALTER TABLE notification DROP COLUMN title;
        ALTER TABLE notification DROP COLUMN message;
    END IF;

    -- Новый вид уведомления cleaning_needed: ограничения со старым списком видов пересоздаются
    IF EXISTS (SELECT 1 FROM pg_constraint
                WHERE conrelid = 'notification'::regclass AND conname = 'notification_kind_valid'
                  AND pg_get_constraintdef(oid) NOT LIKE '%cleaning_needed%') THEN
        ALTER TABLE notification DROP CONSTRAINT notification_kind_valid;
        ALTER TABLE notification DROP CONSTRAINT IF EXISTS notification_subject;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'notification'::regclass AND conname = 'notification_kind_valid') THEN
        ALTER TABLE notification ADD CONSTRAINT notification_kind_valid CHECK (kind IN (
            'booking_request', 'booking_confirm', 'booking_cancelled_by_client',
            'booking_cancelled_by_admin', 'booking_expired', 'review', 'cleaning_needed',
            'staff_added', 'staff_removed', 'institution_deleted'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'notification'::regclass AND conname = 'notification_subject') THEN
        ALTER TABLE notification ADD CONSTRAINT notification_subject CHECK (
            (kind IN ('booking_request', 'booking_confirm', 'booking_cancelled_by_client',
                      'booking_cancelled_by_admin', 'booking_expired', 'review', 'cleaning_needed')
                AND booking_id IS NOT NULL AND institution_id IS NULL
                AND role IS NULL AND institution_name IS NULL)
            OR (kind IN ('staff_added', 'staff_removed')
                AND institution_id IS NOT NULL AND role IS NOT NULL
                AND booking_id IS NULL AND institution_name IS NULL)
            OR (kind = 'institution_deleted'
                AND institution_name IS NOT NULL
                AND booking_id IS NULL AND institution_id IS NULL AND role IS NULL));
    END IF;
END
$$;

-- Номер комнаты: прежнее ограничение UNIQUE (institution_id, number) занимало номера и у удалённых
-- комнат. Оно заменяется уникальным индексом только для неудалённых комнат.
DO $$
DECLARE
    old_unique RECORD;
BEGIN
    FOR old_unique IN
        SELECT c.conname
          FROM pg_constraint c
         WHERE c.conrelid = 'room'::regclass AND c.contype = 'u'
           AND (SELECT array_agg(a.attname::text ORDER BY a.attname)
                  FROM unnest(c.conkey) AS k(attnum)
                  JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum)
               = ARRAY['institution_id', 'number']
    LOOP
        EXECUTE format('ALTER TABLE room DROP CONSTRAINT %I', old_unique.conname);
    END LOOP;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_room_number_active
    ON room (institution_id, number) WHERE deleted_at IS NULL;

-- Индексы уведомлений создаются после приведения структуры (им нужны столбцы kind и booking_id)
CREATE INDEX IF NOT EXISTS idx_notification_unviewed
    ON notification (client_id) WHERE viewed_at IS NULL;

-- На одну бронь одновременно может быть только один неотвеченный запрос подтверждения
CREATE UNIQUE INDEX IF NOT EXISTS uq_notification_open_confirm
    ON notification (booking_id) WHERE kind = 'booking_confirm' AND viewed_at IS NULL;
