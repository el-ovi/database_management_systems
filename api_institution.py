import access
import cities
import db
import notifications
import uploads
from router import ApiError, route
from validators import check_email, parse_hhmm, require_phone, require_text

AMENITY_KEYS = ["wifi", "coffee", "cafeteria", "printer", "parking", "air_conditioning"]


@route("GET", "/api/my/institutions", auth=True)
def my_institutions(req):
    """Учреждения, где пользователь числится сотрудником, и его роль в каждом."""
    sql = """
        SELECT i.institution_id, i.name, i.city, i.address, i.photo, e.role
          FROM employee e
          JOIN institution i ON i.institution_id = e.institution_id
         WHERE e.client_id = %s
         ORDER BY i.name
    """
    return {"institutions": db.fetch_all(sql, (req.user["client_id"],))}


@route("GET", "/api/my/role", auth=True)
def my_role(req):
    inst_id = req.int_arg("institution_id")
    role = access.role_in(req.user["client_id"], inst_id)
    if role is None:
        raise ApiError(403, "Вы не работаете в этом учреждении")
    return {"role": role}


@route("POST", "/api/upload", auth=True)
def upload(req):
    return {"file": uploads.save_data_url(req.body.get("data"))}


def _known_cities():
    """Города, в которых уже есть учреждения, от самых популярных к редким."""
    rows = db.fetch_all(
        "SELECT city, COUNT(*) AS cnt FROM institution GROUP BY city ORDER BY cnt DESC, city")
    return [row["city"] for row in rows]


@route("GET", "/api/city/search", auth=True)
def search_city(req):
    """Выпадающий список при вводе города: города существующих учреждений, название которых начинается
    с введённого (без учёта регистра, «ё» = «е»)."""
    typed = cities.normalize(req.query.get("q"))
    if not typed:
        return {"cities": []}
    found = [city for city in _known_cities() if cities.normalize(city).startswith(typed)]
    return {"cities": found[:8]}


@route("GET", "/api/city/suggest", auth=True)
def suggest_city(req):
    """Подсказка при вводе города: тот же город в другой записи или похожее название."""
    typed = str(req.query.get("q") or "").strip()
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


@route("POST", "/api/institution/save", auth=True)
def save_institution(req):
    """Создаёт учреждение (создатель становится директором) или изменяет существующее."""
    body = req.body
    user = req.user

    name = require_text(body.get("name"), 100, "Название")
    city = require_text(body.get("city"), 60, "Город")
    address = require_text(body.get("address"), 150, "Адрес")
    phone = require_phone(body.get("phone"))
    email = check_email(require_text(body.get("email"), 100, "Почта"))
    opening = parse_hhmm(body.get("opening"), "Время открытия")
    closing = parse_hhmm(body.get("closing"), "Время закрытия")
    photo = uploads.check_name(body.get("photo"))
    amenities = body.get("amenities")

    # Если такой город уже есть (отличается регистром, ё, дефисом), пишем его так же,
    # чтобы в списке городов не было дублей вроде «москва» и «Москва».
    # Просто похожие названия (опечатки) сервер сам не меняет: их предлагает форма.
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
                (user["client_id"], inst_id),
            )
            _save_amenities(cur, inst_id, amenities)
        return {"institution_id": inst_id}

    try:
        inst_id = int(inst_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Некорректное учреждение")
    access.require_role(req, inst_id, access.DIRECTOR)

    old = db.fetch_one("SELECT photo FROM institution WHERE institution_id = %s", (inst_id,))
    with db.transaction() as cur:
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
    if photo and old and old["photo"] and old["photo"] != photo:
        uploads.delete(old["photo"])
    return {"institution_id": inst_id}


@route("POST", "/api/institution/delete", auth=True)
def delete_institution(req):
    """Директор удаляет учреждение целиком: комнаты, тарифы, брони, отзывы и сотрудников.

    Пока в учреждении есть брони, которые ещё не закончились («создана», «активна»,
    «в процессе»), удалить его нельзя: клиенты рассчитывают на эти брони.
    Остальные сотрудники получают уведомление.
    """
    try:
        inst_id = int(req.body.get("institution_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Не указано учреждение")
    access.require_role(req, inst_id, access.DIRECTOR)

    with db.transaction() as cur:
        cur.execute("SELECT name, photo FROM institution WHERE institution_id = %s FOR UPDATE", (inst_id,))
        inst = cur.fetchone()
        if inst is None:
            raise ApiError(404, "Учреждение не найдено или уже удалено")
        # Блокируем комнаты: параллельная новая бронь дождётся и получит отказ, а не потеряется
        cur.execute("SELECT photo FROM room WHERE institution_id = %s FOR UPDATE", (inst_id,))
        room_photos = [row["photo"] for row in cur.fetchall() if row["photo"]]

        cur.execute(
            """
            SELECT COUNT(*) AS open_count
              FROM booking b JOIN room r ON r.room_id = b.room_id
             WHERE r.institution_id = %s
               AND b.status IN ('создана', 'активна', 'в процессе') AND b.end_time > %s
            """,
            (inst_id, db.now()))
        if cur.fetchone()["open_count"]:
            raise ApiError(409, "В учреждении есть действующие брони. Удалить его можно, когда они закончатся или будут отменены.")

        cur.execute(
            "SELECT client_id FROM employee WHERE institution_id = %s AND client_id <> %s",
            (inst_id, req.user["client_id"]))
        colleagues = [row["client_id"] for row in cur.fetchall()]
        # Учреждение исчезнет, поэтому его название сохраняется только в этих уведомлениях
        notifications.send(cur, colleagues, "institution_deleted", institution_name=inst["name"])

        # Брони ссылаются на комнаты без каскада, поэтому удаляются первыми;
        # остальное (комнаты, тарифы, удобства, сотрудники, отзывы) удаляется каскадом
        cur.execute("DELETE FROM booking WHERE room_id IN (SELECT room_id FROM room WHERE institution_id = %s)", (inst_id,))
        cur.execute("DELETE FROM institution WHERE institution_id = %s", (inst_id,))

    for photo in room_photos + ([inst["photo"]] if inst["photo"] else []):
        uploads.delete(photo)
    return {"ok": True}
