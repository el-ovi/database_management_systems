import re

import psycopg2.errors

import db
import sessions
from router import ApiError, route
from sqlparts import full_name_sql
from validators import check_full_name, looks_like_phone, normalize_phone, require_phone, split_full_name

LOGIN_RE = re.compile(r"[\w.\-]{3,50}")
HAS_LETTER_RE = re.compile(r"[^\W\d_]")

MIN_PASSWORD = 6
MAX_PASSWORD_BYTES = 72   # bcrypt в pgcrypto учитывает только первые 72 байта

BAD_LOGIN_PASSWORD = "Неправильный логин или пароль"


def _start_session(req, row):
    req.new_token = sessions.create(row["client_id"], row["login"])
    return {"user": {"client_id": row["client_id"], "login": row["login"]}}


def create_client(body):
    """Проверяет данные регистрации и создаёт клиента. Возвращает {"client_id", "login"}.

    Используется и при самостоятельной регистрации, и когда директор регистрирует сотрудника.
    """
    login = str(body.get("login") or "").strip()
    password = str(body.get("password") or "")
    password2 = str(body.get("password2") or "")

    if not login or not password or not password2 or not str(body.get("phone") or "").strip():
        raise ApiError(400, "Заполните логин, пароль, повтор пароля и телефон")
    if not LOGIN_RE.fullmatch(login) or not HAS_LETTER_RE.search(login):
        raise ApiError(400, "Логин: 3-50 символов, буквы, цифры, точка, дефис и подчёркивание, "
                            "хотя бы одна буква")
    if len(password) < MIN_PASSWORD:
        raise ApiError(400, f"Пароль должен быть не короче {MIN_PASSWORD} символов")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ApiError(400, "Пароль слишком длинный")
    if password != password2:
        raise ApiError(400, "Пароли не совпадают")
    phone = require_phone(body.get("phone"))
    # Необязательное поле, но если заполнено, то по правилам ФИО; в базе хранится по частям
    last_name, first_name, patronymic = split_full_name(check_full_name(body.get("full_name")))

    # Пароль в базу попадает только в виде хеша: crypt + соль bcrypt
    sql = """
        INSERT INTO client (login, phone, password_hash, last_name, first_name, patronymic)
        VALUES (%s, %s, crypt(%s, gen_salt('bf')), %s, %s, %s)
        RETURNING client_id, login
    """
    try:
        return db.fetch_one(sql, (login, phone, password, last_name, first_name, patronymic))
    except psycopg2.errors.UniqueViolation as exc:
        if exc.diag.constraint_name == "client_phone_key":
            raise ApiError(409, "Этот номер телефона уже зарегистрирован")
        raise ApiError(409, "Такой логин уже занят")


@route("POST", "/api/register")
def register(req):
    return _start_session(req, create_client(req.body))


@route("POST", "/api/login")
def login(req):
    ident = str(req.body.get("login") or "").strip()
    password = str(req.body.get("password") or "")
    if not ident or not password:
        raise ApiError(400, "Введите логин или телефон и пароль")

    # Определяем, что ввели: телефон или логин, и ищем по нужному столбцу
    if looks_like_phone(ident):
        phone = normalize_phone(ident)
        if phone is None:
            raise ApiError(401, BAD_LOGIN_PASSWORD)
        account = db.fetch_one("SELECT client_id, login FROM client WHERE phone = %s", (phone,))
    else:
        account = db.fetch_one("SELECT client_id, login FROM client WHERE login = %s", (ident,))
    if account is None:
        raise ApiError(401, BAD_LOGIN_PASSWORD)

    check = db.fetch_one(
        "SELECT password_hash = crypt(%s, password_hash) AS ok FROM client WHERE client_id = %s",
        (password, account["client_id"]),
    )
    if not check or not check["ok"]:
        raise ApiError(401, BAD_LOGIN_PASSWORD)

    return _start_session(req, account)


@route("POST", "/api/logout")
def logout(req):
    sessions.destroy(req.token)
    req.drop_cookie = True
    return {"ok": True}


@route("GET", "/api/me")
def me(req):
    if req.user is None:
        return {"user": None}
    row = db.fetch_one(
        f"SELECT client_id, login, phone, {full_name_sql()} AS full_name FROM client WHERE client_id = %s",
        (req.user["client_id"],),
    )
    if row is None:
        # Учётную запись удалили, а сессия осталась
        sessions.destroy(req.token)
        req.drop_cookie = True
        return {"user": None}
    return {"user": row}
