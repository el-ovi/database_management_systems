from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal

import psycopg2.errors

import access
import config
import db
import notifications
from router import ApiError, route
from validators import clean_text, parse_date, parse_hhmm, require_phone


def _working_window(opening, closing):
    """Границы рабочего дня учреждения. Если закрытие не позже открытия,
    считаем, что учреждение работает до конца суток."""
    if closing <= opening:
        return opening, time(23, 59, 59)
    return opening, closing


@route("POST", "/api/bookings", auth=True)
def create_booking(req):
    """Заявка на бронь от клиента или от локального администратора на месте."""
    body = req.body
    user = req.user

    try:
        room_id = int(body.get("room_id"))
        tariff_id = int(body.get("tariff_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Выберите комнату и тариф")

    room = db.fetch_one(
        """
        SELECT r.room_id, r.institution_id, i.opening_time, i.closing_time
          FROM room r
          JOIN institution i ON i.institution_id = r.institution_id
         WHERE r.room_id = %s AND r.deleted_at IS NULL
        """,
        (room_id,),
    )
    if room is None:
        raise ApiError(404, "Комната не найдена или удалена")

    tariff = db.fetch_one(
        "SELECT price_per_hour FROM tariff WHERE tariff_id = %s AND room_id = %s",
        (tariff_id, room_id),
    )
    if tariff is None:
        raise ApiError(400, "Этот тариф не относится к выбранной комнате")

    # Время брони
    day = parse_date(body.get("date"))
    start = datetime.combine(day, parse_hhmm(body.get("start"), "Время начала"))
    end = datetime.combine(day, parse_hhmm(body.get("end"), "Время конца"))
    if start <= datetime.now():
        raise ApiError(400, "Время начала уже прошло")
    if end <= start:
        raise ApiError(400, "Время конца должно быть позже времени начала")

    opening, closing = _working_window(room["opening_time"], room["closing_time"])
    if start.time() < opening or end.time() > closing:
        raise ApiError(400, "Бронь должна укладываться в часы работы: "
                            f"{room['opening_time']:%H:%M} - {room['closing_time']:%H:%M}")

    # Стоимость = длительность в часах * цена тарифа за час
    hours = Decimal((end - start).total_seconds()) / Decimal(3600)
    total_price = (hours * tariff["price_per_hour"]).quantize(Decimal("0.01"), ROUND_HALF_UP)

    # Контакты
    contact_phone = require_phone(body.get("contact_phone"))
    contact_name = clean_text(body.get("contact_name"), 150, "Имя клиента")
    comment = clean_text(body.get("comment"), 1000, "Комментарий")

    if body.get("as_staff"):
        # Бронь на месте: клиента ищем по телефону, если его нет - client_id пустой
        access.require_role(req, room["institution_id"], access.LOCAL_ADMIN)
        found = db.fetch_one("SELECT client_id FROM client WHERE phone = %s", (contact_phone,))
        client_id = found["client_id"] if found else None
    else:
        client_id = user["client_id"]

    sql = """
        INSERT INTO booking (client_id, room_id, start_time, end_time, status, total_price,
                             paid_at, comment, contact_name, contact_phone)
        VALUES (%s, %s, %s, %s, 'создана', %s, NULL, %s, %s, %s)
        RETURNING booking_id, total_price
    """
    try:
        with db.transaction() as cur:
            cur.execute(sql, (client_id, room_id, start, end, total_price,
                              comment, contact_name, contact_phone))
            row = cur.fetchone()
            # Локальные администраторы узнают о новом запросе (кроме того, кто оформил его сам)
            recipients = [cid for cid in notifications.local_admins(cur, room["institution_id"])
                          if not (body.get("as_staff") and cid == user["client_id"])]
            notifications.send(cur, recipients, "booking_request", booking_id=row["booking_id"])
    except psycopg2.errors.ExclusionViolation:
        raise ApiError(409, "Это время занято другой бронью или временем на уборку "
                            f"({config.CLEANING_MINUTES} минут после каждой брони)")
    return row
