import contextlib
from datetime import datetime

import psycopg2
import psycopg2.errors as pgerr
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

import config

_pool = None
_cleaning_minutes_cache = None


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
    global _pool, _cleaning_minutes_cache
    if _pool is not None:
        _pool.closeall()
        _pool = None
    _cleaning_minutes_cache = None


@contextlib.contextmanager
def transaction():
    """Одна транзакция: commit при успехе, rollback при любой ошибке."""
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
    global _cleaning_minutes_cache
    with open(config.SCHEMA_FILE, encoding="utf-8") as f:
        script = f.read()
    with transaction() as cur:
        cur.execute(script)
    _cleaning_minutes_cache = None
    get_cleaning_minutes()


def get_cleaning_minutes():
    """Возвращает длительность буфера уборки (в минутах) из единого источника истины в БД."""
    global _cleaning_minutes_cache
    if _cleaning_minutes_cache is None:
        row = fetch_one("SELECT get_cleaning_minutes() AS minutes")
        _cleaning_minutes_cache = int(row["minutes"])
    return _cleaning_minutes_cache


UNIQUE_VIOLATION = "23505"
EXCLUSION_VIOLATION = "23P01"
FOREIGN_KEY_VIOLATION = "23503"


def error_code(exc):
    if isinstance(exc, psycopg2.Error):
        return exc.pgcode
    return None


RETRYABLE = tuple(
    getattr(pgerr, name)
    for name in ("DeadlockDetected", "SerializationFailure")
    if hasattr(pgerr, name)
)


def translate_error(exc):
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
    """Текущее время по часам сервера приложения (без часового пояса)."""
    return datetime.now()
