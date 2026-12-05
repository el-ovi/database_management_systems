import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOAD_DIR = os.path.join(STATIC_DIR, "uploads")
SCHEMA_FILE = os.path.join(BASE_DIR, "sql", "schema.sql")

HOST = "coworking.local."
PORT = 80
SERVICE = "Coworking Web._http._tcp.local."

DB = {
    "host": os.environ.get("CW_DB_HOST", "localhost"),
    "port": int(os.environ.get("CW_DB_PORT", "5432")),
    "dbname": os.environ.get("CW_DB_NAME", "coworking"),
    "user": os.environ.get("CW_DB_USER", "postgres"),
    "password": os.environ.get("CW_DB_PASSWORD", "sqlpa55"),
}
DB_POOL_MIN = 1
DB_POOL_MAX = 10

# Сессии
SESSION_COOKIE = "cw_session"
SESSION_TTL_HOURS = 12

DEFAULT_CITY = "Москва"
RETENTION_YEARS = 3                     
MDNS_CHECK_SECONDS = 5
MIN_PHONE_SEARCH_DIGITS = 7             
CLEANING_MINUTES = 15                   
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
