import contextlib
from datetime import datetime

import psycopg2
import psycopg2.errors as pgerr
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import config

_pool = None


def init_pool():
    """Создаёт пул соединений. Вызывается один раз при старте."""
    global _pool
    _pool = ThreadedConnectionPool(
        config.DB_POOL_MIN,
        config.DB_POOL_MAX,
        cursor_factory=RealDictCursor,
        **config.DB,
    )


def close_pool():
    global _pool
    if _pool is not None:
        _pool.closeall()
        _pool = None


@contextlib.contextmanager
def transaction():
    """Одна транзакция: commit при успехе, rollback при любой ошибке.

    Внутри блока with можно выполнить несколько запросов подряд, и они
    либо применятся все, либо не применятся совсем.
    """
    conn = _pool.getconn()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _pool.putconn(conn)


def fetch_all(sql, params=None):
    with transaction() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def fetch_one(sql, params=None):
    with transaction() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def execute(sql, params=None):
    """Запрос без результата. Возвращает число затронутых строк."""
    with transaction() as cur:
        cur.execute(sql, params)
        return cur.rowcount


def apply_schema():
    """Выполняет sql/schema.sql. Скрипт безопасно запускать повторно."""
    with open(config.SCHEMA_FILE, encoding="utf-8") as f:
        script = f.read()
    with transaction() as cur:
        cur.execute(script)


# Коды ошибок PostgreSQL, которые сервисы обрабатывают отдельно
UNIQUE_VIOLATION = "23505"
EXCLUSION_VIOLATION = "23P01"
FOREIGN_KEY_VIOLATION = "23503"


def error_code(exc):
    """Код ошибки psycopg2 или None, если это не ошибка БД."""
    if isinstance(exc, psycopg2.Error):
        return exc.pgcode
    return None


# Ошибки, при которых безопасно повторить весь запрос: транзакция уже откатилась
RETRYABLE = tuple(getattr(pgerr, name) for name in ("DeadlockDetected", "SerializationFailure")
                  if hasattr(pgerr, name))


def translate_error(exc):
    """Понятный пользователю ответ (статус, текст) для ошибки БД или None, если ошибка неизвестна.

    Большинство нарушений ограничений предотвращается проверками до запроса;
    здесь они ловятся на случай гонки двух запросов или обхода интерфейса.
    """
    checks = [
        ("UniqueViolation", 409, "Такая запись уже существует"),
        ("ExclusionViolation", 409, "Это время занято другой бронью или временем на уборку"),
        ("ForeignKeyViolation", 409, "Связанная запись не найдена или на неё есть ссылки"),
        ("NotNullViolation", 400, "Не заполнено обязательное поле"),
        ("CheckViolation", 400, "Значение не подходит под ограничения данных"),
        ("StringDataRightTruncation", 400, "Слишком длинное значение"),
        ("NumericValueOutOfRange", 400, "Число вне допустимого диапазона"),
        ("InvalidTextRepresentation", 400, "Некорректное значение"),
        ("DeadlockDetected", 503, "Сервер занят, повторите действие"),
        ("SerializationFailure", 503, "Сервер занят, повторите действие"),
        ("LockNotAvailable", 503, "Сервер занят, повторите действие"),
        ("QueryCanceled", 503, "Запрос выполнялся слишком долго"),
    ]
    for name, status, message in checks:
        cls = getattr(pgerr, name, None)
        if cls is not None and isinstance(exc, cls):
            return status, message
    if isinstance(exc, (psycopg2.OperationalError, psycopg2.InterfaceError)):
        return 503, "Нет связи с базой данных, попробуйте позже"
    return None


def now():
    """Текущее время по часам сервера приложения (без часового пояса).

    Брони хранятся в этом же виде, поэтому все сравнения со временем делаем
    параметром из Python, а не функцией now() самой БД: у БД может быть другой часовой пояс.
    """
    return datetime.now()
