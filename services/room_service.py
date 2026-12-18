"""Бизнес-логика управления комнатами и тарифами (консолидированные транзакции)."""
from decimal import Decimal, InvalidOperation

import psycopg2.errors

import access
import db
import uploads
from router import ApiError
from validators import clean_text, require_text

MAX_PRICE = Decimal("99999999.99")


def _parse_tariffs(raw):
    if not isinstance(raw, list):
        raise ApiError(400, "Некорректный список тарифов")
    tariffs = []
    for row in raw:
        if not isinstance(row, dict):
            raise ApiError(400, "Некорректный список тарифов")
        name = clean_text(row.get("name"), 100, "Название тарифа")
        price_raw = str(row.get("price_per_hour") if row.get("price_per_hour") is not None else "").strip()
        if name is None and not price_raw:
            continue
        if name is None or not price_raw:
            raise ApiError(400, "В каждой строке тарифа заполните и название, и цену")
        try:
            price = Decimal(price_raw.replace(",", ".").replace(" ", ""))
        except InvalidOperation:
            raise ApiError(400, f"Тариф «{name}»: цена должна быть числом")
        if not price.is_finite() or price < 0 or price > MAX_PRICE:
            raise ApiError(400, f"Тариф «{name}»: цена вне допустимых пределов")
        tariff_id = row.get("tariff_id")
        try:
            tariff_id = int(tariff_id) if tariff_id else None
        except (TypeError, ValueError):
            raise ApiError(400, "Некорректный тариф")
        tariffs.append({"tariff_id": tariff_id, "name": name, "price": price.quantize(Decimal("0.01"))})
    if not tariffs:
        raise ApiError(400, "Добавьте хотя бы один тариф")
    return tariffs


def _check_number(raw):
    text = str(raw if raw is not None else "").strip()
    if not text:
        raise ApiError(400, "Укажите номер комнаты")
    if not text.isascii() or not text.isdigit() or not 1 <= int(text) <= 9999:
        raise ApiError(400, "Номер комнаты: введите целое число")
    return int(text)


def _check_capacity(raw):
    try:
        capacity = int(raw)
    except (TypeError, ValueError):
        raise ApiError(400, "Вместимость должна быть целым числом")
    if not 1 <= capacity <= 10000:
        raise ApiError(400, "Вместимость: от 1 до 10000")
    return capacity


def _sync_tariffs(cur, room_id, tariffs):
    cur.execute("SELECT tariff_id FROM tariff WHERE room_id = %s", (room_id,))
    existing = {row["tariff_id"] for row in cur.fetchall()}
    keep = set()
    for t in tariffs:
        if t["tariff_id"] in existing:
            keep.add(t["tariff_id"])
            cur.execute(
                "UPDATE tariff SET name = %s, price_per_hour = %s WHERE tariff_id = %s AND room_id = %s",
                (t["name"], t["price"], t["tariff_id"], room_id),
            )
        else:
            cur.execute(
                "INSERT INTO tariff (room_id, name, price_per_hour) VALUES (%s, %s, %s)",
                (room_id, t["name"], t["price"]),
            )
    for tariff_id in existing - keep:
        cur.execute("DELETE FROM tariff WHERE tariff_id = %s", (tariff_id,))


def save_room(req, body):
    room_id = body.get("room_id")
    if room_id:
        try:
            room_id = int(room_id)
        except (TypeError, ValueError):
            raise ApiError(400, "Некорректная комната")
        inst_id = None
    else:
        try:
            inst_id = int(body.get("institution_id"))
        except (TypeError, ValueError):
            raise ApiError(400, "Не указано учреждение")
        room_id = None

    name = require_text(body.get("name"), 100, "Название комнаты")
    capacity = _check_capacity(body.get("capacity"))
    tariffs = _parse_tariffs(body.get("tariffs"))
    photo = uploads.check_name(body.get("photo"))
    old_photo = None

    try:
        with db.transaction() as cur:
            if room_id is not None:
                cur.execute(
                    "SELECT institution_id, number, photo FROM room "
                    "WHERE room_id = %s AND deleted_at IS NULL FOR UPDATE",
                    (room_id,),
                )
                current = cur.fetchone()
                if current is None:
                    raise ApiError(404, "Комната не найдена или удалена")
                inst_id = current["institution_id"]
                old_photo = current["photo"]
                number = _check_number(body.get("number")) if str(body.get("number") or "").strip() else current["number"]
            else:
                number = _check_number(body.get("number"))

            cur.execute("SELECT 1 FROM institution WHERE institution_id = %s FOR UPDATE", (inst_id,))
            if cur.fetchone() is None:
                raise ApiError(404, "Учреждение не найдено")

            access.require_role(req, inst_id, access.SYS_ADMIN)

            cur.execute(
                """
                SELECT 1 AS taken FROM room
                 WHERE institution_id = %s AND deleted_at IS NULL
                   AND lower(name) = lower(%s) AND room_id IS DISTINCT FROM %s
                """,
                (inst_id, name, room_id),
            )
            if cur.fetchone():
                raise ApiError(409, "Комната с таким названием уже есть в этом учреждении")

            cur.execute(
                "SELECT 1 AS taken FROM room "
                "WHERE institution_id = %s AND number = %s AND deleted_at IS NULL "
                "AND room_id IS DISTINCT FROM %s",
                (inst_id, number, room_id),
            )
            if cur.fetchone():
                raise ApiError(409, f"Комната с номером {number} уже есть в этом учреждении")

            if room_id is not None:
                cur.execute(
                    "UPDATE room SET number = %s, name = %s, capacity = %s, photo = COALESCE(%s, photo) "
                    "WHERE room_id = %s",
                    (number, name, capacity, photo, room_id),
                )
            else:
                cur.execute(
                    "INSERT INTO room (institution_id, number, name, capacity, photo) "
                    "VALUES (%s, %s, %s, %s, %s) RETURNING room_id",
                    (inst_id, number, name, capacity, photo),
                )
                room_id = cur.fetchone()["room_id"]
            _sync_tariffs(cur, room_id, tariffs)
    except psycopg2.errors.UniqueViolation:
        raise ApiError(409, "Комната с таким номером уже существует")

    if photo and old_photo and old_photo != photo:
        uploads.delete(old_photo)
    return room_id


def delete_room(req, raw_room_id):
    try:
        room_id = int(raw_room_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Не указана комната")

    room_photo = None
    with db.transaction() as cur:
        cur.execute(
            "SELECT institution_id, photo FROM room WHERE room_id = %s AND deleted_at IS NULL FOR UPDATE",
            (room_id,),
        )
        room = cur.fetchone()
        if room is None:
            raise ApiError(404, "Комната не найдена или уже удалена")
        access.require_role(req, room["institution_id"], access.SYS_ADMIN)
        room_photo = room["photo"]

        cur.execute(
            """
            SELECT COUNT(*) FILTER (WHERE status IN ('создана', 'активна', 'в процессе') AND end_time > %s) AS open_count,
                   COUNT(*) AS total
              FROM booking WHERE room_id = %s
            """,
            (db.now(), room_id),
        )
        counts = cur.fetchone()
        if counts["open_count"]:
            raise ApiError(409, "У комнаты есть действующие брони. Дождитесь их окончания или отмены.")
        cur.execute("DELETE FROM tariff WHERE room_id = %s", (room_id,))
        if counts["total"] == 0:
            cur.execute("DELETE FROM room WHERE room_id = %s", (room_id,))
        else:
            cur.execute(
                "UPDATE room SET deleted_at = %s, status = 'занята', photo = NULL WHERE room_id = %s",
                (db.now(), room_id),
            )
    uploads.delete(room_photo)
