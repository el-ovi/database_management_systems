"""Бизнес-логика создания, просмотра и отмены бронирований клиента."""
from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal

import psycopg2.errors

import access
import db
import notifications
from router import ApiError
from validators import clean_text, parse_date, parse_hhmm, require_phone


def _working_window(opening, closing):
    if closing <= opening:
        return opening, time(23, 59, 59)
    return opening, closing


def create_booking(req, body):
    user = req.user
    try:
        room_id = int(body.get("room_id"))
        tariff_id = int(body.get("tariff_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Выберите комнату и тариф")

    day = parse_date(body.get("date"))
    start = datetime.combine(day, parse_hhmm(body.get("start"), "Время начала"))
    end = datetime.combine(day, parse_hhmm(body.get("end"), "Время конца"))
    if start <= datetime.now():
        raise ApiError(400, "Время начала уже прошло")
    if end <= start:
        raise ApiError(400, "Время конца должно быть позже времени начала")

    contact_phone = require_phone(body.get("contact_phone"))
    contact_name = clean_text(body.get("contact_name"), 150, "Имя клиента")
    comment = clean_text(body.get("comment"), 1000, "Комментарий")

    try:
        with db.transaction() as cur:
            # FOR SHARE защищает от параллельного удаления комнаты/учреждения в момент бронирования
            cur.execute(
                """
                SELECT r.room_id, r.institution_id, i.opening_time, i.closing_time
                  FROM room r
                  JOIN institution i ON i.institution_id = r.institution_id
                 WHERE r.room_id = %s AND r.deleted_at IS NULL
                 FOR SHARE OF r
                """,
                (room_id,),
            )
            room = cur.fetchone()
            if room is None:
                raise ApiError(404, "Комната не найдена или удалена")

            cur.execute(
                "SELECT price_per_hour FROM tariff WHERE tariff_id = %s AND room_id = %s",
                (tariff_id, room_id),
            )
            tariff = cur.fetchone()
            if tariff is None:
                raise ApiError(400, "Этот тариф не относится к выбранной комнате")

            opening, closing = _working_window(room["opening_time"], room["closing_time"])
            if start.time() < opening or end.time() > closing:
                raise ApiError(
                    400,
                    f"Бронь должна укладываться в часы работы: {room['opening_time']:%H:%M} - {room['closing_time']:%H:%M}",
                )

            hours = Decimal((end - start).total_seconds()) / Decimal(3600)
            total_price = (hours * tariff["price_per_hour"]).quantize(Decimal("0.01"), ROUND_HALF_UP)

            if body.get("as_staff"):
                access.require_role(req, room["institution_id"], access.LOCAL_ADMIN)
                cur.execute("SELECT client_id FROM client WHERE phone = %s", (contact_phone,))
                found = cur.fetchone()
                client_id = found["client_id"] if found else None
            else:
                client_id = user["client_id"]

            cur.execute(
                """
                INSERT INTO booking (client_id, room_id, start_time, end_time, status, total_price,
                                     paid_at, comment, contact_name, contact_phone)
                VALUES (%s, %s, %s, %s, 'создана', %s, NULL, %s, %s, %s)
                RETURNING booking_id, total_price
                """,
                (client_id, room_id, start, end, total_price, comment, contact_name, contact_phone),
            )
            row = cur.fetchone()
            recipients = [
                cid
                for cid in notifications.local_admins(cur, room["institution_id"])
                if not (body.get("as_staff") and cid == user["client_id"])
            ]
            notifications.send(cur, recipients, "booking_request", booking_id=row["booking_id"])
    except psycopg2.errors.ExclusionViolation:
        cleaning_minutes = db.get_cleaning_minutes()
        raise ApiError(
            409,
            f"Это время занято другой бронью или временем на уборку ({cleaning_minutes} минут после каждой брони)",
        )
    return row


def get_client_bookings(client_id):
    sql = """
        SELECT b.booking_id, b.status, b.start_time, b.end_time, b.total_price,
               r.name AS room_name, r.number AS room_number, r.photo,
               i.name AS institution_name
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
          JOIN institution i ON i.institution_id = r.institution_id
         WHERE b.client_id = %s AND b.status IN ('создана', 'активна', 'в процессе')
         ORDER BY b.start_time, b.booking_id
    """
    return db.fetch_all(sql, (client_id,))


def cancel_client_booking(client_id, raw_booking_id):
    try:
        booking_id = int(raw_booking_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Не указана бронь")

    with db.transaction() as cur:
        cur.execute(
            """
            UPDATE booking SET status = 'отменена'
             WHERE booking_id = %s AND client_id = %s AND status IN ('создана', 'активна')
            RETURNING room_id
            """,
            (booking_id, client_id),
        )
        if cur.fetchone() is None:
            raise ApiError(
                409,
                "Эту бронь уже нельзя отменить: она не найдена, идёт сейчас, отменена или завершена",
            )
        notifications.tell_admins_cancelled(cur, booking_id)
        notifications.close_confirmations(cur, booking_id)
