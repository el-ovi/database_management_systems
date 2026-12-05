"""Работа локального администратора (страница 2.3) и клининга (страница 2.4)."""
from datetime import datetime, timedelta

import psycopg2.errors

import access
import config
import db
import notifications
from router import ApiError, route
from validators import parse_date


@route("GET", "/api/shift/rooms", auth=True)
def shift_rooms(req):
    inst_id = req.int_arg("institution_id")
    access.require_role(req, inst_id, access.LOCAL_ADMIN)
    sql = """
        SELECT room_id, number, name, capacity, photo, status
          FROM room
         WHERE institution_id = %s AND deleted_at IS NULL
         ORDER BY number
    """
    return {"rooms": db.fetch_all(sql, (inst_id,))}


@route("GET", "/api/shift/bookings", auth=True)
def shift_bookings(req):
    """Запросы бронирования учреждения, которые ещё нужно подтвердить на месте."""
    inst_id = req.int_arg("institution_id")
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
    return {"bookings": db.fetch_all(sql, (inst_id,))}


def _booking_for_staff(req, booking_id):
    """Бронь вместе с учреждением; проверяет, что пользователь - локальный администратор."""
    try:
        booking_id = int(booking_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Не указана бронь")
    row = db.fetch_one(
        """
        SELECT b.booking_id, b.client_id, b.status, b.total_price, b.start_time, b.end_time,
               b.room_id, r.number AS room_number, r.name AS room_name, r.institution_id, r.status AS room_status,
               i.name AS institution_name
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
          JOIN institution i ON i.institution_id = r.institution_id
         WHERE b.booking_id = %s
        """,
        (booking_id,))
    if row is None:
        raise ApiError(404, "Бронь не найдена")
    access.require_role(req, row["institution_id"], access.LOCAL_ADMIN)
    return row


@route("POST", "/api/booking/activate", auth=True)
def activate_booking(req):
    """Кнопка «Активировать бронь».

    Клиенту с учётной записью уходит уведомление с просьбой подтвердить бронь: когда он откроет
    его, появится окно, где бронь можно подтвердить или отменить. Клиента без записи
    (бронь оформлена на месте) подтверждать некому: он стоит перед администратором,
    поэтому бронь активируется сразу.
    """
    booking = _booking_for_staff(req, req.body.get("booking_id"))
    if booking["status"] != "создана":
        raise ApiError(409, "Бронь уже обработана, обновите страницу")
    if booking["end_time"] <= db.now():
        raise ApiError(409, "Время брони уже прошло")

    if booking["client_id"] is None:
        done = db.execute(
            "UPDATE booking SET status = 'активна' WHERE booking_id = %s AND status = 'создана'",
            (booking["booking_id"],))
        if not done:
            raise ApiError(409, "Бронь уже обработана, обновите страницу")
        return {"mode": "direct"}

    try:
        with db.transaction() as cur:
            notifications.send(cur, [booking["client_id"]], "booking_confirm", booking_id=booking["booking_id"])
    except psycopg2.errors.UniqueViolation:
        # частичный уникальный индекс: на одну бронь один неотвеченный запрос
        raise ApiError(409, "Клиенту уже отправлен запрос, ожидайте ответа")
    return {"mode": "requested"}


@route("POST", "/api/booking/complete", auth=True)
def complete_booking(req):
    """Кнопка «Подтвердить бронь»: клиент пришёл, бронь становится «в процессе», комната занята, оплата зафиксирована."""
    booking = _booking_for_staff(req, req.body.get("booking_id"))
    if booking["status"] != "активна":
        raise ApiError(409, "Подтвердить можно только активную бронь")
    # Подтвердить можно не раньше чем за EARLY_CONFIRM_MINUTES до начала и до конца брони включительно
    now = db.now()
    earliest = booking["start_time"] - timedelta(minutes=config.EARLY_CONFIRM_MINUTES)
    if now < earliest or now > booking["end_time"]:
        raise ApiError(409, "Бронь указана на другое время")
    if booking["room_status"] != "свободна":
        raise ApiError(409, "Комната сейчас не свободна: дождитесь окончания уборки или предыдущей брони")

    with db.transaction() as cur:
        cur.execute(
            """
            UPDATE booking SET status = 'в процессе', paid_at = %s
             WHERE booking_id = %s AND status = 'активна'
            """,
            (db.now(), booking["booking_id"]))
        if cur.rowcount == 0:
            raise ApiError(409, "Бронь уже обработана, обновите страницу")
        cur.execute(
            "UPDATE room SET status = 'занята' WHERE room_id = %s AND status = 'свободна' AND deleted_at IS NULL",
            (booking["room_id"],))
        if cur.rowcount == 0:
            raise ApiError(409, "Состояние комнаты изменилось, обновите страницу")
    return {"ok": True}


@route("POST", "/api/room/ready", auth=True)
def room_ready(req):
    """Окно ПодтвУб: комната убрана и проверена, статус «уборка» меняется на «свободна»."""
    try:
        room_id = int(req.body.get("room_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Не указана комната")
    room = db.fetch_one("SELECT institution_id FROM room WHERE room_id = %s", (room_id,))
    if room is None:
        raise ApiError(404, "Комната не найдена")
    access.require_role(req, room["institution_id"], access.LOCAL_ADMIN)
    done = db.execute(
        "UPDATE room SET status = 'свободна' WHERE room_id = %s AND status = 'уборка' AND deleted_at IS NULL",
        (room_id,))
    if not done:
        raise ApiError(409, "Состояние комнаты уже изменилось, обновите страницу")
    return {"ok": True}


@route("GET", "/api/cleaning", auth=True)
def cleaning(req):
    """Номера комнат, которые нужно убрать."""
    inst_id = req.int_arg("institution_id")
    access.require_role(req, inst_id, access.CLEANER)
    rows = db.fetch_all(
        "SELECT room_id, number FROM room "
        "WHERE institution_id = %s AND status = 'уборка' AND deleted_at IS NULL ORDER BY number",
        (inst_id,))
    return {"rooms": rows}


@route("GET", "/api/shift/day", auth=True)
def room_day(req):
    """Окно ЛокАдКомнЧек: брони комнаты за выбранные сутки вместе со временем на уборку."""
    room_id = req.int_arg("room_id")
    day = parse_date(req.arg("date"))
    room = db.fetch_one("SELECT institution_id FROM room WHERE room_id = %s AND deleted_at IS NULL", (room_id,))
    if room is None:
        raise ApiError(404, "Комната не найдена")
    access.require_role(req, room["institution_id"], access.LOCAL_ADMIN)

    day_start = datetime.combine(day, datetime.min.time())
    day_end = day_start + timedelta(days=1)
    cleaning = timedelta(minutes=config.CLEANING_MINUTES)
    rows = db.fetch_all(
        """
        SELECT booking_id, start_time, end_time, status, (client_id IS NOT NULL) AS has_account
          FROM booking
         WHERE room_id = %s AND status <> 'отменена'
           AND start_time < %s AND end_time > %s
         ORDER BY start_time
        """,
        (room_id, day_end, day_start - cleaning))
    return {"bookings": rows, "cleaning_minutes": config.CLEANING_MINUTES}


@route("POST", "/api/booking/cancel", auth=True)
def cancel_booking(req):
    """Локальный администратор отменяет запрос брони («создана» или «активна»).

    Клиенту с учётной записью уходит уведомление; время освобождается для других.
    """
    booking = _booking_for_staff(req, req.body.get("booking_id"))
    if booking["status"] not in ("создана", "активна"):
        raise ApiError(409, "Отменить можно только бронь в статусе «создана» или «активна», обновите страницу")

    with db.transaction() as cur:
        cur.execute(
            "UPDATE booking SET status = 'отменена' "
            "WHERE booking_id = %s AND status IN ('создана', 'активна') RETURNING room_id",
            (booking["booking_id"],))
        if cur.fetchone() is None:
            raise ApiError(409, "Бронь уже обработана, обновите страницу")
        notifications.close_confirmations(cur, booking["booking_id"])
        notifications.send(cur, [booking["client_id"]], "booking_cancelled_by_admin", booking_id=booking["booking_id"])
    return {"ok": True}


@route("POST", "/api/booking/finish", auth=True)
def finish_booking(req):
    """Окно ЛокАдКомнЧек: бронь «в процессе» заканчивается досрочно и становится «завершена».

    Время окончания становится текущим (но не раньше начала), поэтому освободившееся время
    можно забронировать, а комната сразу идёт на уборку.
    """
    booking = _booking_for_staff(req, req.body.get("booking_id"))
    if booking["status"] != "в процессе":
        raise ApiError(409, "Окончить можно только бронь в статусе «в процессе», обновите страницу")

    with db.transaction() as cur:
        cur.execute(
            """
            UPDATE booking
               SET status = 'завершена',
                   end_time = LEAST(end_time, GREATEST(%s, start_time + interval '1 minute'))
             WHERE booking_id = %s AND status = 'в процессе'
            """,
            (db.now(), booking["booking_id"]))
        if cur.rowcount == 0:
            raise ApiError(409, "Бронь уже обработана, обновите страницу")
        cur.execute(
            "UPDATE room SET status = 'уборка' WHERE room_id = %s AND status = 'занята' AND deleted_at IS NULL",
            (booking["room_id"],))
        if cur.rowcount:
            notifications.request_cleaning(cur, booking["booking_id"])
        notifications.request_review(cur, booking["booking_id"])
    return {"ok": True}
