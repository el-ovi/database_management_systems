"""Бизнес-логика публичного каталога учреждений, комнат, расписания и отзывов."""
from datetime import date, datetime, timedelta

import psycopg2.errors

import config
import db
from router import ApiError
from validators import clean_text, parse_date

AMENITY_COLUMNS = "a.wifi, a.coffee, a.cafeteria, a.printer, a.parking, a.air_conditioning"


def get_cities():
    rows = db.fetch_all("SELECT DISTINCT city FROM institution ORDER BY city")
    return {"cities": [r["city"] for r in rows], "default": config.DEFAULT_CITY}


def get_institutions_by_city(city):
    sql = f"""
        SELECT i.institution_id, i.name, i.city, i.address, i.photo,
               ir.avg_rating,
               fr.name AS room_name,
               ft.price_per_hour,
               {AMENITY_COLUMNS}
          FROM institution i
          LEFT JOIN institution_rating ir ON ir.institution_id = i.institution_id
          LEFT JOIN amenity a ON a.institution_id = i.institution_id
          LEFT JOIN LATERAL (
                SELECT room_id, name
                  FROM room
                 WHERE institution_id = i.institution_id AND deleted_at IS NULL
                 ORDER BY number
                 LIMIT 1) fr ON TRUE
          LEFT JOIN LATERAL (
                SELECT price_per_hour
                  FROM tariff
                 WHERE room_id = fr.room_id
                 ORDER BY tariff_id
                 LIMIT 1) ft ON TRUE
         WHERE i.city = %s
         ORDER BY i.name
    """
    return db.fetch_all(sql, (city,))


def get_institution_details(inst_id, user):
    sql = f"""
        SELECT i.institution_id, i.name, i.city, i.address, i.phone, i.email,
               i.opening_time, i.closing_time, i.photo,
               ir.avg_rating, COALESCE(ir.review_count, 0) AS review_count,
               {AMENITY_COLUMNS}
          FROM institution i
          LEFT JOIN institution_rating ir ON ir.institution_id = i.institution_id
          LEFT JOIN amenity a ON a.institution_id = i.institution_id
         WHERE i.institution_id = %s
    """
    row = db.fetch_one(sql, (inst_id,))
    if row is None:
        raise ApiError(404, "Учреждение не найдено")

    row["can_review"] = False
    if user is not None:
        check = db.fetch_one(
            """
            SELECT EXISTS (SELECT 1
                             FROM booking b
                             JOIN room r ON r.room_id = b.room_id
                            WHERE r.institution_id = %(inst)s
                              AND b.client_id = %(client)s
                              AND b.status = 'завершена')
                   AND NOT EXISTS (SELECT 1
                                     FROM review
                                    WHERE institution_id = %(inst)s
                                      AND client_id = %(client)s) AS allowed
            """,
            {"inst": inst_id, "client": user["client_id"]},
        )
        row["can_review"] = bool(check["allowed"])
    return row


def get_institution_rooms(inst_id):
    sql = """
        SELECT r.room_id, r.number, r.name, r.capacity, r.photo, r.status,
               COALESCE((SELECT json_agg(json_build_object(
                                    'tariff_id', t.tariff_id,
                                    'name', t.name,
                                    'price_per_hour', t.price_per_hour)
                                  ORDER BY t.tariff_id)
                           FROM tariff t
                          WHERE t.room_id = r.room_id), '[]'::json) AS tariffs
          FROM room r
         WHERE r.institution_id = %s AND r.deleted_at IS NULL
         ORDER BY CASE r.status WHEN 'свободна' THEN 0 WHEN 'уборка' THEN 1 ELSE 2 END,
                  r.number
    """
    return db.fetch_all(sql, (inst_id,))


def get_day_bookings(room_id, raw_date):
    day = parse_date(raw_date)
    cleaning_minutes = db.get_cleaning_minutes()
    day_start = datetime.combine(day, datetime.min.time())
    day_end = day_start + timedelta(days=1)
    cleaning = timedelta(minutes=cleaning_minutes)
    sql = """
        SELECT start_time, end_time
          FROM booking
         WHERE room_id = %s
           AND status <> 'отменена'
           AND start_time < %s
           AND end_time > %s
         ORDER BY start_time
    """
    rows = db.fetch_all(sql, (room_id, day_end, day_start - cleaning))
    return {"bookings": rows, "cleaning_minutes": cleaning_minutes}


def get_booked_days(room_id, raw_month, include_history=False):
    try:
        year, month = (int(part) for part in raw_month.split("-"))
        first = date(year, month, 1)
    except (ValueError, TypeError):
        raise ApiError(400, "Месяц указывается в виде ГГГГ-ММ")
    following = date(year + (month == 12), month % 12 + 1, 1)
    statuses = ("создана", "активна", "в процессе") + (("завершена",) if include_history else ())
    rows = db.fetch_all(
        """
        SELECT DISTINCT start_time::date AS day
          FROM booking
         WHERE room_id = %s AND status = ANY(%s) AND start_time >= %s AND start_time < %s
         ORDER BY day
        """,
        (
            room_id,
            list(statuses),
            datetime.combine(first, datetime.min.time()),
            datetime.combine(following, datetime.min.time()),
        ),
    )
    return [row["day"] for row in rows]


def get_reviews(inst_id, limit=None):
    sql = """
        SELECT rv.review_id, c.login, rv.rating, rv.comment
          FROM review rv
          JOIN client c ON c.client_id = rv.client_id
         WHERE rv.institution_id = %s
         ORDER BY rv.review_id DESC
    """
    params = [inst_id]
    if limit is not None and limit > 0:
        sql += " LIMIT %s"
        params.append(limit)
    return db.fetch_all(sql, params)


def add_review(client_id, body):
    try:
        inst_id = int(body.get("institution_id"))
        rating = int(body.get("rating"))
    except (TypeError, ValueError):
        raise ApiError(400, "Укажите учреждение и оценку")
    if not 1 <= rating <= 5:
        raise ApiError(400, "Оценка должна быть от 1 до 5")
    comment = clean_text(body.get("comment"), 2000, "Комментарий")

    try:
        with db.transaction() as cur:
            cur.execute(
                """
                SELECT 1 AS ok
                  FROM booking b
                  JOIN room r ON r.room_id = b.room_id
                 WHERE r.institution_id = %s AND b.client_id = %s AND b.status = 'завершена'
                 LIMIT 1
                """,
                (inst_id, client_id),
            )
            if cur.fetchone() is None:
                raise ApiError(403, "Оценить учреждение можно после завершённой брони")
            cur.execute(
                "INSERT INTO review (institution_id, client_id, rating, comment) VALUES (%s, %s, %s, %s)",
                (inst_id, client_id, rating, comment),
            )
            cur.execute(
                """
                UPDATE notification SET viewed_at = %s
                 WHERE client_id = %s AND kind = 'review' AND viewed_at IS NULL
                   AND booking_id IN (SELECT b.booking_id FROM booking b
                                        JOIN room r ON r.room_id = b.room_id
                                       WHERE r.institution_id = %s)
                """,
                (db.now(), client_id, inst_id),
            )
    except psycopg2.errors.UniqueViolation:
        raise ApiError(409, "Вы уже оставили отзыв об этом учреждении")
