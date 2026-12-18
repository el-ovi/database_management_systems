"""Бизнес-логика смены локального администратора и клининга (консолидированные транзакции)."""
from datetime import datetime, timedelta

import psycopg2.errors

import access
import config
import db
import notifications
from router import ApiError
from validators import parse_date


def get_shift_rooms(req, inst_id):
    access.require_role(req, inst_id, access.LOCAL_ADMIN)
    sql = """
        SELECT room_id, number, name, capacity, photo, status
          FROM room
         WHERE institution_id = %s AND deleted_at IS NULL
         ORDER BY number
    """
    return db.fetch_all(sql, (inst_id,))


def get_shift_bookings(req, inst_id):
    access.require_role(req, inst_id, access.LOCAL_ADMIN)
    sql = """
        SELECT b.booking_id, b.status, b.total_price, b.start_time, b.end_time,
               b.contact_name, b.contact_phone, b.client_id,
               c.login, r.number AS room_number,
               EXISTS (SELECT 1 FROM notification n
                        WHERE n.booking_id = b.booking_id AND n.kind = 'booking_confirm'
                          AND n.viewed_at IS NULL) AS awaiting
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
          LEFT JOIN client c ON c.client_id = b.client_id
         WHERE r.institution_id = %s
           AND b.status IN ('создана', 'активна')
         ORDER BY b.start_time, b.booking_id
    """
    return db.fetch_all(sql, (inst_id,))


def _lock_booking_for_staff(cur, req, raw_booking_id, lock_room=False):
    try:
        booking_id = int(raw_booking_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Не указана бронь")
    lock_clause = "FOR UPDATE OF b, r" if lock_room else "FOR UPDATE OF b"
    cur.execute(
        f"""
        SELECT b.booking_id, b.client_id, b.status, b.total_price, b.start_time, b.end_time,
               b.room_id, r.number AS room_number, r.name AS room_name, r.institution_id, r.status AS room_status,
               i.name AS institution_name
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
          JOIN institution i ON i.institution_id = r.institution_id
         WHERE b.booking_id = %s
         {lock_clause}
        """,
        (booking_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, "Бронь не найдена")
    access.require_role(req, row["institution_id"], access.LOCAL_ADMIN)
    return row


def activate_booking(req, raw_booking_id):
    try:
        with db.transaction() as cur:
            booking = _lock_booking_for_staff(cur, req, raw_booking_id)
            if booking["status"] != "создана":
                raise ApiError(409, "Бронь уже обработана, обновите страницу")
            if booking["end_time"] <= db.now():
                raise ApiError(409, "Время брони уже прошло")

            if booking["client_id"] is None:
                cur.execute(
                    "UPDATE booking SET status = 'активна' WHERE booking_id = %s AND status = 'создана'",
                    (booking["booking_id"],),
                )
                return "direct"

            notifications.send(cur, [booking["client_id"]], "booking_confirm", booking_id=booking["booking_id"])
            return "requested"
    except psycopg2.errors.UniqueViolation:
        raise ApiError(409, "Клиенту уже отправлен запрос, ожидайте ответа")


def complete_booking_checkin(req, raw_booking_id):
    with db.transaction() as cur:
        booking = _lock_booking_for_staff(cur, req, raw_booking_id, lock_room=True)
        if booking["status"] != "активна":
            raise ApiError(409, "Подтвердить можно только активную бронь")
        now = db.now()
        earliest = booking["start_time"] - timedelta(minutes=config.EARLY_CONFIRM_MINUTES)
        if now < earliest or now > booking["end_time"]:
            raise ApiError(409, "Бронь указана на другое время")
        if booking["room_status"] != "свободна":
            raise ApiError(409, "Комната сейчас не свободна: дождитесь окончания уборки или предыдущей брони")

        cur.execute(
            "UPDATE booking SET status = 'в процессе', paid_at = %s WHERE booking_id = %s",
            (now, booking["booking_id"]),
        )
        cur.execute(
            "UPDATE room SET status = 'занята' WHERE room_id = %s AND deleted_at IS NULL",
            (booking["room_id"],),
        )


def mark_room_ready(req, raw_room_id):
    try:
        room_id = int(raw_room_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Не указана комната")
    with db.transaction() as cur:
        cur.execute(
            "SELECT institution_id, status FROM room WHERE room_id = %s AND deleted_at IS NULL FOR UPDATE",
            (room_id,),
        )
        room = cur.fetchone()
        if room is None:
            raise ApiError(404, "Комната не найдена")
        access.require_role(req, room["institution_id"], access.LOCAL_ADMIN)
        if room["status"] != "уборка":
            raise ApiError(409, "Состояние комнаты уже изменилось, обновите страницу")
        cur.execute("UPDATE room SET status = 'свободна' WHERE room_id = %s", (room_id,))


def get_cleaning_rooms(req, inst_id):
    access.require_role(req, inst_id, access.CLEANER)
    return db.fetch_all(
        "SELECT room_id, number FROM room "
        "WHERE institution_id = %s AND status = 'уборка' AND deleted_at IS NULL ORDER BY number",
        (inst_id,),
    )


def get_room_day_schedule(req, room_id, raw_date):
    day = parse_date(raw_date)
    room = db.fetch_one("SELECT institution_id FROM room WHERE room_id = %s AND deleted_at IS NULL", (room_id,))
    if room is None:
        raise ApiError(404, "Комната не найдена")
    access.require_role(req, room["institution_id"], access.LOCAL_ADMIN)

    cleaning_minutes = db.get_cleaning_minutes()
    day_start = datetime.combine(day, datetime.min.time())
    day_end = day_start + timedelta(days=1)
    cleaning = timedelta(minutes=cleaning_minutes)
    rows = db.fetch_all(
        """
        SELECT booking_id, start_time, end_time, status, (client_id IS NOT NULL) AS has_account
          FROM booking
         WHERE room_id = %s AND status <> 'отменена'
           AND start_time < %s AND end_time > %s
         ORDER BY start_time
        """,
        (room_id, day_end, day_start - cleaning),
    )
    return {"bookings": rows, "cleaning_minutes": cleaning_minutes}


def cancel_booking_by_staff(req, raw_booking_id):
    with db.transaction() as cur:
        booking = _lock_booking_for_staff(cur, req, raw_booking_id)
        if booking["status"] not in ("создана", "активна"):
            raise ApiError(409, "Отменить можно только бронь в статусе «создана» или «активна», обновите страницу")

        cur.execute("UPDATE booking SET status = 'отменена' WHERE booking_id = %s", (booking["booking_id"],))
        notifications.close_confirmations(cur, booking["booking_id"])
        notifications.send(cur, [booking["client_id"]], "booking_cancelled_by_admin", booking_id=booking["booking_id"])


def finish_booking_early(req, raw_booking_id):
    with db.transaction() as cur:
        booking = _lock_booking_for_staff(cur, req, raw_booking_id, lock_room=True)
        if booking["status"] != "в процессе":
            raise ApiError(409, "Окончить можно только бронь в статусе «в процессе», обновите страницу")

        cur.execute(
            """
            UPDATE booking
               SET status = 'завершена',
                   end_time = LEAST(end_time, GREATEST(%s, start_time + interval '1 minute'))
             WHERE booking_id = %s
            """,
            (db.now(), booking["booking_id"]),
        )
        cur.execute(
            "UPDATE room SET status = 'уборка' WHERE room_id = %s AND status = 'занята' AND deleted_at IS NULL",
            (booking["room_id"],),
        )
        if cur.rowcount:
            notifications.request_cleaning(cur, booking["booking_id"])
        notifications.request_review(cur, booking["booking_id"])
