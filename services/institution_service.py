"""Бизнес-логика управления учреждениями, удобствами, городами и загрузкой фото."""
import access
import cities
import db
import notifications
import uploads
from router import ApiError
from validators import check_email, parse_hhmm, require_phone, require_text

AMENITY_KEYS = ["wifi", "coffee", "cafeteria", "printer", "parking", "air_conditioning"]


def get_user_institutions(client_id):
    sql = """
        SELECT i.institution_id, i.name, i.city, i.address, i.photo, e.role
          FROM employee e
          JOIN institution i ON i.institution_id = e.institution_id
         WHERE e.client_id = %s
         ORDER BY i.name
    """
    return db.fetch_all(sql, (client_id,))


def get_user_role(client_id, inst_id):
    role = access.role_in(client_id, inst_id)
    if role is None:
        raise ApiError(403, "Вы не работаете в этом учреждении")
    return role


def upload_photo(req, body):
    """Загрузка изображения с обязательной привязкой к бизнес-сущности и проверкой прав."""
    entity = str(body.get("entity") or "").strip().lower()
    if entity not in ("institution", "room"):
        raise ApiError(400, "Укажите назначение загружаемого файла (institution или room)")

    if entity == "institution":
        raw_inst_id = body.get("institution_id")
        if raw_inst_id is not None and raw_inst_id != "":
            try:
                inst_id = int(raw_inst_id)
            except (TypeError, ValueError):
                raise ApiError(400, "Некорректное учреждение")
            access.require_role(req, inst_id, access.DIRECTOR)
        # Если institution_id не передан — загрузка для создания нового учреждения текущим пользователем
    elif entity == "room":
        raw_room_id = body.get("room_id")
        raw_inst_id = body.get("institution_id")
        if raw_room_id is not None and raw_room_id != "":
            try:
                room_id = int(raw_room_id)
            except (TypeError, ValueError):
                raise ApiError(400, "Некорректная комната")
            room = db.fetch_one(
                "SELECT institution_id FROM room WHERE room_id = %s AND deleted_at IS NULL",
                (room_id,),
            )
            if room is None:
                raise ApiError(404, "Комната не найдена или удалена")
            inst_id = room["institution_id"]
        else:
            try:
                inst_id = int(raw_inst_id)
            except (TypeError, ValueError):
                raise ApiError(400, "Для загрузки фото комнаты укажите учреждение")
        access.require_role(req, inst_id, access.SYS_ADMIN)

    return uploads.save_data_url(body.get("data"))


def _known_cities():
    rows = db.fetch_all(
        "SELECT city, COUNT(*) AS cnt FROM institution GROUP BY city ORDER BY cnt DESC, city"
    )
    return [row["city"] for row in rows]


def search_cities(query):
    typed = cities.normalize(query)
    if not typed:
        return []
    return [city for city in _known_cities() if cities.normalize(city).startswith(typed)][:8]


def suggest_city(query):
    typed = str(query or "").strip()
    kind, city = cities.find_match(typed, _known_cities())
    if kind is None or city == typed:
        return {"kind": None, "city": None}
    return {"kind": kind, "city": city}


def _save_amenities(cur, inst_id, data):
    data = data if isinstance(data, dict) else {}
    values = [bool(data.get(key)) for key in AMENITY_KEYS]
    columns = ", ".join(AMENITY_KEYS)
    placeholders = ", ".join(["%s"] * len(AMENITY_KEYS))
    updates = ", ".join(f"{key} = EXCLUDED.{key}" for key in AMENITY_KEYS)
    cur.execute(
        f"""
        INSERT INTO amenity (institution_id, {columns})
        VALUES (%s, {placeholders})
        ON CONFLICT (institution_id) DO UPDATE SET {updates}
        """,
        [inst_id] + values,
    )


def save_institution(req, body):
    name = require_text(body.get("name"), 100, "Название")
    city = require_text(body.get("city"), 60, "Город")
    address = require_text(body.get("address"), 150, "Адрес")
    phone = require_phone(body.get("phone"))
    email = check_email(require_text(body.get("email"), 100, "Почта"))
    opening = parse_hhmm(body.get("opening"), "Время открытия")
    closing = parse_hhmm(body.get("closing"), "Время закрытия")
    photo = uploads.check_name(body.get("photo"))
    amenities = body.get("amenities")

    kind, known = cities.find_match(city, _known_cities())
    if kind == "same":
        city = known

    inst_id = body.get("institution_id")
    if not inst_id:
        with db.transaction() as cur:
            cur.execute(
                """
                INSERT INTO institution (name, city, address, phone, email,
                                         opening_time, closing_time, photo)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING institution_id
                """,
                (name, city, address, phone, email, opening, closing, photo),
            )
            inst_id = cur.fetchone()["institution_id"]
            cur.execute(
                "INSERT INTO employee (client_id, institution_id, role) VALUES (%s, %s, 'директор')",
                (req.user["client_id"], inst_id),
            )
            _save_amenities(cur, inst_id, amenities)
        return inst_id

    try:
        inst_id = int(inst_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Некорректное учреждение")
    access.require_role(req, inst_id, access.DIRECTOR)

    old_photo = None
    with db.transaction() as cur:
        cur.execute("SELECT photo FROM institution WHERE institution_id = %s FOR UPDATE", (inst_id,))
        old = cur.fetchone()
        if old is None:
            raise ApiError(404, "Учреждение не найдено")
        old_photo = old["photo"]
        cur.execute(
            """
            UPDATE institution
               SET name = %s, city = %s, address = %s, phone = %s, email = %s,
                   opening_time = %s, closing_time = %s, photo = COALESCE(%s, photo)
             WHERE institution_id = %s
            """,
            (name, city, address, phone, email, opening, closing, photo, inst_id),
        )
        _save_amenities(cur, inst_id, amenities)
    if photo and old_photo and old_photo != photo:
        uploads.delete(old_photo)
    return inst_id


def delete_institution(req, raw_inst_id):
    try:
        inst_id = int(raw_inst_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Не указано учреждение")
    access.require_role(req, inst_id, access.DIRECTOR)

    with db.transaction() as cur:
        cur.execute("SELECT name, photo FROM institution WHERE institution_id = %s FOR UPDATE", (inst_id,))
        inst = cur.fetchone()
        if inst is None:
            raise ApiError(404, "Учреждение не найдено или уже удалено")

        cur.execute("SELECT photo FROM room WHERE institution_id = %s FOR UPDATE", (inst_id,))
        room_photos = [row["photo"] for row in cur.fetchall() if row["photo"]]

        cur.execute(
            """
            SELECT COUNT(*) AS open_count
              FROM booking b JOIN room r ON r.room_id = b.room_id
             WHERE r.institution_id = %s
               AND b.status IN ('создана', 'активна', 'в процессе') AND b.end_time > %s
            """,
            (inst_id, db.now()),
        )
        if cur.fetchone()["open_count"]:
            raise ApiError(
                409,
                "В учреждении есть действующие брони. Удалить его можно, когда они закончатся или будут отменены.",
            )

        cur.execute(
            "SELECT client_id FROM employee WHERE institution_id = %s AND client_id <> %s",
            (inst_id, req.user["client_id"]),
        )
        colleagues = [row["client_id"] for row in cur.fetchall()]
        notifications.send(cur, colleagues, "institution_deleted", institution_name=inst["name"])

        cur.execute(
            "DELETE FROM booking WHERE room_id IN (SELECT room_id FROM room WHERE institution_id = %s)",
            (inst_id,),
        )
        cur.execute("DELETE FROM institution WHERE institution_id = %s", (inst_id,))

    for photo in room_photos + ([inst["photo"]] if inst["photo"] else []):
        uploads.delete(photo)
