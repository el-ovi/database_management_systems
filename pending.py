"""Временные запросы одного пользователя другому.

Так работает добавление сотрудника: директор просит клиента разрешить использовать
его данные, и окно ПодтвСотр появляется у клиента сразу. Запросы хранятся в памяти
сервера и живут недолго. Подтверждение брони устроено иначе: это уведомление в БД.
"""
import secrets
import threading
import time

import config

GRANT_VALID_SECONDS = 600   # сколько после согласия директор может завершить добавление

_requests = {}
_lock = threading.Lock()


def _state(req, now):
    """Текущий статус с учётом времени ожидания."""
    if req["status"] == "pending" and now - req["created"] > config.PENDING_TTL_SECONDS:
        return "expired"
    if req["status"] == "granted" and now - req["answered"] > GRANT_VALID_SECONDS:
        return "expired"
    return req["status"]


def _purge(now):
    stale = [rid for rid, r in _requests.items() if now - r["created"] > GRANT_VALID_SECONDS * 2]
    for rid in stale:
        del _requests[rid]


def create(kind, to_client_id, from_client_id, institution_id, payload):
    """Создаёт запрос. Возвращает его идентификатор."""
    now = time.time()
    rid = secrets.token_urlsafe(12)
    with _lock:
        _purge(now)
        _requests[rid] = {
            "request_id": rid, "kind": kind, "to_client_id": to_client_id,
            "from_client_id": from_client_id, "institution_id": institution_id,
            "payload": dict(payload), "status": "pending", "created": now, "answered": None,
        }
    return rid


def get(request_id):
    """Копия запроса с актуальным статусом или None."""
    with _lock:
        req = _requests.get(request_id)
        if req is None:
            return None
        copy = dict(req)
        copy["status"] = _state(req, time.time())
        return copy


def pending_for(client_id):
    """Запросы, которые ждут ответа этого клиента."""
    now = time.time()
    with _lock:
        return [dict(r) for r in _requests.values()
                if r["to_client_id"] == client_id and _state(r, now) == "pending"]


def answer(request_id, client_id, accept):
    """Ответ получателя. Возвращает запрос или None, если отвечать уже нельзя."""
    now = time.time()
    with _lock:
        req = _requests.get(request_id)
        if req is None or req["to_client_id"] != client_id or _state(req, now) != "pending":
            return None
        req["status"] = "granted" if accept else "refused"
        req["answered"] = now
        return dict(req)


def cancel(request_id, from_client_id):
    """Отправитель отозвал запрос."""
    with _lock:
        req = _requests.get(request_id)
        if req is not None and req["from_client_id"] == from_client_id and req["status"] == "pending":
            req["status"] = "cancelled"


def consume(request_id):
    """Убирает использованный запрос."""
    with _lock:
        _requests.pop(request_id, None)
