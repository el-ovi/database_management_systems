"""Ограничение частоты попыток входа и регистрации (rate limiting)."""
import math
import threading
import time

import config
from router import ApiError

# ключ (action, client_ip) -> {"attempts": int, "blocked_until": float, "updated_at": float}
_records = {}
_lock = threading.Lock()


def check(action, client_ip):
    """Проверяет, не находится ли клиент в таймауте. При блокировке выбрасывает 429."""
    key = (action, client_ip or "unknown")
    now = time.monotonic()
    with _lock:
        rec = _records.get(key)
        if rec is None:
            return
        if rec["blocked_until"] > now:
            remaining = max(1, math.ceil(rec["blocked_until"] - now))
            raise ApiError(
                429,
                f"Превышено число попыток ({config.AUTH_RATE_LIMIT_ATTEMPTS}). "
                f"Повторите через {remaining} сек.",
            )
        if rec["blocked_until"] > 0 and rec["blocked_until"] <= now:
            del _records[key]


def register_attempt(action, client_ip):
    """Фиксирует попытку. При достижении лимита включает таймаут на 30 секунд."""
    key = (action, client_ip or "unknown")
    now = time.monotonic()
    with _lock:
        rec = _records.get(key)
        if rec is None or (rec["blocked_until"] > 0 and rec["blocked_until"] <= now):
            rec = {"attempts": 0, "blocked_until": 0.0, "updated_at": now}
            _records[key] = rec

        rec["attempts"] += 1
        rec["updated_at"] = now
        if rec["attempts"] >= config.AUTH_RATE_LIMIT_ATTEMPTS:
            rec["blocked_until"] = now + config.AUTH_RATE_LIMIT_TIMEOUT_SECONDS
            rec["attempts"] = 0


def reset(action, client_ip):
    """Сбрасывает счётчик попыток после успешного входа."""
    key = (action, client_ip or "unknown")
    with _lock:
        _records.pop(key, None)


def cleanup():
    """Удаляет устаревшие записи. Вызывается из scheduler.py."""
    now = time.monotonic()
    ttl = max(config.AUTH_RATE_LIMIT_TIMEOUT_SECONDS * 4, 300)
    with _lock:
        expired = [
            key
            for key, rec in _records.items()
            if rec["blocked_until"] <= now and (now - rec["updated_at"]) > ttl
        ]
        for key in expired:
            del _records[key]
