import secrets
import threading
import time

import config

# токен -> {"client_id", "login", "expires"}
_sessions = {}
_lock = threading.Lock()


def create(client_id, login):
    """Создаёт сессию и возвращает её токен."""
    token = secrets.token_urlsafe(32)
    expires = time.time() + config.SESSION_TTL_HOURS * 3600
    with _lock:
        _sessions[token] = {"client_id": client_id, "login": login, "expires": expires}
    return token


def get(token):
    """Возвращает данные пользователя по токену или None."""
    if not token:
        return None
    with _lock:
        session = _sessions.get(token)
        if session is None:
            return None
        if session["expires"] < time.time():
            del _sessions[token]
            return None
        return {"client_id": session["client_id"], "login": session["login"]}


def destroy(token):
    with _lock:
        _sessions.pop(token, None)


def cleanup():
    """Удаляет просроченные сессии. Вызывается из фоновой задачи."""
    now = time.time()
    with _lock:
        for token in [t for t, s in _sessions.items() if s["expires"] < now]:
            del _sessions[token]
