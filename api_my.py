"""Брони текущего пользователя (страница «Мои брони») и изменение его данных."""
import psycopg2.errors

import db
import notifications
from router import ApiError, route
from validators import check_full_name, require_phone, split_full_name


@route("GET", "/api/my/bookings", auth=True)
def my_bookings(req):
    """Брони клиента, которые ещё не закончились: создана, активна, в процессе."""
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
    return {"bookings": db.fetch_all(sql, (req.user["client_id"],))}


@route("POST", "/api/my/bookings/cancel", auth=True)
def cancel_my_booking(req):
    """Клиент отменяет свою бронь (пока она «создана» или «активна»).

    Время освобождается сразу: отменённые брони не учитываются ни в расписании,
    ни в проверке пересечений. Локальные администраторы учреждения получают уведомление.
    """
    try:
        booking_id = int(req.body.get("booking_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Не указана бронь")
    client_id = req.user["client_id"]

    with db.transaction() as cur:
        cur.execute(
            """
            UPDATE booking SET status = 'отменена'
             WHERE booking_id = %s AND client_id = %s AND status IN ('создана', 'активна')
            RETURNING room_id
            """,
            (booking_id, client_id))
        booking = cur.fetchone()
        if booking is None:
            raise ApiError(409, "Эту бронь уже нельзя отменить: она не найдена, идёт сейчас, отменена или завершена")

        notifications.tell_admins_cancelled(cur, booking_id)
        # Если администратор просил подтвердить эту бронь, просьба больше не нужна
        notifications.close_confirmations(cur, booking_id)
    return {"ok": True}


@route("POST", "/api/me/update", auth=True)
def update_me(req):
    """Окно «Изменение данных пользователя»: имя и номер телефона."""
    last_name, first_name, patronymic = split_full_name(check_full_name(req.body.get("full_name")))
    phone = require_phone(req.body.get("phone"))
    try:
        db.execute(
            "UPDATE client SET last_name = %s, first_name = %s, patronymic = %s, phone = %s "
            "WHERE client_id = %s",
            (last_name, first_name, patronymic, phone, req.user["client_id"]))
    except psycopg2.errors.UniqueViolation:
        raise ApiError(409, "Этот номер телефона уже зарегистрирован")
    return {"ok": True}
