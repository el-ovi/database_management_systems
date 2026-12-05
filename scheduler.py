"""Фоновые задачи сервера. Запускается один раз из main.py в потоке-демоне."""
import os
import threading
import time
from datetime import timedelta

import config
import db
import notifications
import sessions

CYCLE_SECONDS = 10          # как часто выполняются задачи по броням и комнатам
HOUSEKEEPING_EVERY = 360    # раз в 360 циклов (около часа): очистка данных и файлов
ORPHAN_FILE_AGE = 24 * 3600

_stop = threading.Event()


def cancel_overdue_bookings():
    """Заявки, которые не подтвердили до конца времени брони, отменяются."""
    return db.execute(
        "UPDATE booking SET status = 'отменена' WHERE status IN ('создана', 'активна') AND end_time <= %s",
        (db.now(),))


def cancel_unanswered_confirmations():
    """Клиент не ответил на просьбу подтвердить бронь за CONFIRM_REQUEST_MINUTES: бронь отменяется."""
    border = db.now() - timedelta(minutes=config.CONFIRM_REQUEST_MINUTES)
    with db.transaction() as cur:
        cur.execute(
            "UPDATE notification SET viewed_at = %s "
            "WHERE kind = 'booking_confirm' AND viewed_at IS NULL AND created_at < %s "
            "RETURNING client_id, booking_id",
            (db.now(), border))
        for request in cur.fetchall():
            cur.execute(
                "UPDATE booking SET status = 'отменена' WHERE booking_id = %s AND status = 'создана' "
                "RETURNING booking_id",
                (request["booking_id"],))
            if cur.fetchone() is not None:
                notifications.send(cur, [request["client_id"]], "booking_expired", booking_id=request["booking_id"])


def finish_ended_bookings():
    """Когда время брони «в процессе» вышло, она становится «завершена», а комната уходит на уборку.
    Клиенту (если у него есть учётная запись) приходит просьба оценить визит."""
    with db.transaction() as cur:
        cur.execute(
            "UPDATE booking SET status = 'завершена' WHERE status = 'в процессе' AND end_time <= %s "
            "RETURNING booking_id, room_id",
            (db.now(),))
        ended = cur.fetchall()
        for booking in ended:
            cur.execute(
                "UPDATE room SET status = 'уборка' WHERE room_id = %s AND status = 'занята' AND deleted_at IS NULL",
                (booking["room_id"],))
            if cur.rowcount:
                notifications.request_cleaning(cur, booking["booking_id"])
            notifications.request_review(cur, booking["booking_id"])
    return len(ended)


def purge_deleted_rooms():
    """Через RETENTION_YEARS после окончания брони данные удалённой комнаты стираются."""
    border = db.now() - timedelta(days=365 * config.RETENTION_YEARS)
    with db.transaction() as cur:
        cur.execute(
            """
            DELETE FROM booking
             WHERE end_time < %s
               AND room_id IN (SELECT room_id FROM room WHERE deleted_at IS NOT NULL)
            """,
            (border,))
        cur.execute(
            """
            DELETE FROM room r
             WHERE r.deleted_at IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM booking b WHERE b.room_id = r.room_id)
            """)


def purge_old_notifications():
    """Просмотренные уведомления хранятся NOTIFICATION_KEEP_DAYS дней, любые - вдвое дольше."""
    border = db.now() - timedelta(days=config.NOTIFICATION_KEEP_DAYS)
    return db.execute(
        "DELETE FROM notification WHERE (viewed_at IS NOT NULL AND viewed_at < %s) OR created_at < %s",
        (border, db.now() - timedelta(days=config.NOTIFICATION_KEEP_DAYS * 6)))


def remove_orphan_uploads():
    """Картинки, которые загрузили, но так и не привязали к учреждению или комнате."""
    rows = db.fetch_all(
        "SELECT photo FROM institution WHERE photo IS NOT NULL "
        "UNION SELECT photo FROM room WHERE photo IS NOT NULL")
    used = {row["photo"] for row in rows}
    border = time.time() - ORPHAN_FILE_AGE
    try:
        names = os.listdir(config.UPLOAD_DIR)
    except OSError:
        return
    for name in names:
        path = os.path.join(config.UPLOAD_DIR, name)
        if name in used or not os.path.isfile(path):
            continue
        if os.path.getmtime(path) < border:
            try:
                os.remove(path)
            except OSError:
                pass


def _safe(task):
    """Ошибка одной задачи (например, база временно недоступна) не должна останавливать остальные."""
    try:
        task()
    except Exception as exc:
        print(f"[scheduler] {task.__name__}: {exc}")


def _loop():
    cycle = 0
    while not _stop.is_set():
        _safe(cancel_unanswered_confirmations)
        _safe(cancel_overdue_bookings)
        _safe(finish_ended_bookings)
        if cycle % HOUSEKEEPING_EVERY == 0:
            _safe(sessions.cleanup)
            _safe(purge_deleted_rooms)
            _safe(purge_old_notifications)
            _safe(remove_orphan_uploads)
        cycle += 1
        _stop.wait(CYCLE_SECONDS)


def start():
    _stop.clear()
    threading.Thread(target=_loop, name="scheduler", daemon=True).start()


def stop():
    _stop.set()
