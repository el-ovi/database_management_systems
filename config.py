import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")
STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOAD_DIR = os.path.join(STATIC_DIR, "uploads")
SCHEMA_FILE = os.path.join(BASE_DIR, "sql", "schema.sql")


def _load_env_file(path: str) -> None:
    """Загружает переменные окружения из файла .env, не перезаписывая уже заданные в системе."""
    if not os.path.isfile(path):
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path=path, override=False)
        return
    except ImportError:
        pass

    with open(path, "r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)


def _require_env(name: str) -> str:
    """Возвращает значение обязательной переменной окружения или выбрасывает ошибку."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Не задана обязательная переменная окружения {name}. "
            f"Создайте файл {ENV_FILE} на основе .env.example или экспортируйте {name} в окружении."
        )
    return value


def _require_int_env(name: str) -> int:
    """Возвращает целочисленное значение обязательной переменной окружения."""
    raw = _require_env(name)
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(
            f"Переменная окружения {name} должна быть целым числом, получено: {raw!r}."
        ) from exc


_load_env_file(ENV_FILE)

HOST = "coworking.local."
PORT = 80
SERVICE = "Coworking Web._http._tcp.local."

# Все параметры подключения к БД берутся строго по именам переменных окружения
DB = {
    "host": _require_env("CW_DB_HOST"),
    "port": _require_int_env("CW_DB_PORT"),
    "dbname": _require_env("CW_DB_NAME"),
    "user": _require_env("CW_DB_USER"),
    "password": _require_env("CW_DB_PASSWORD"),
}
DB_POOL_MIN = 1
DB_POOL_MAX = 10

# Сессии и CSRF-защита
SESSION_COOKIE = "cw_session"
CSRF_COOKIE = "cw_csrf"
CSRF_HEADER = "X-CSRF-Token"
SESSION_TTL_HOURS = 12

# Ограничение попыток входа и регистрации (rate limiting)
AUTH_RATE_LIMIT_ATTEMPTS = 3
AUTH_RATE_LIMIT_TIMEOUT_SECONDS = 30

DEFAULT_CITY = "Москва"
RETENTION_YEARS = 3
MDNS_CHECK_SECONDS = 5
MIN_PHONE_SEARCH_DIGITS = 7
EARLY_CONFIRM_MINUTES = 5

EMAIL_DOMAINS = [
    "com", "org", "net", "edu", "gov", "mil", "int", "info", "biz", "name", "pro", "mobi",
    "ru", "su", "рф", "by", "ua", "kz", "uz", "kg", "tj", "tm", "am", "az", "ge", "md",
    "lv", "lt", "ee",
    "de", "fr", "it", "es", "pt", "nl", "be", "ch", "at", "se", "no", "dk", "fi", "is",
    "ie", "uk", "gb", "pl", "cz", "sk", "hu", "ro", "bg", "rs", "hr", "si", "gr", "eu",
    "us", "ca", "au", "nz", "jp", "cn", "kr", "in", "tr", "il", "ae", "sg", "hk", "tw",
    "br", "ar", "mx", "cl", "za",
    "io", "co", "me", "tv", "cc", "ai", "app", "dev", "tech", "online", "site", "store",
    "shop", "cloud", "email", "space", "team", "studio", "design", "agency", "work",
]
CONFIRM_REQUEST_MINUTES = 10
NOTIFICATION_KEEP_DAYS = 30
PENDING_TTL_SECONDS = 120
MAX_BODY_BYTES = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
