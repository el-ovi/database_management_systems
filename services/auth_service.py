"""Бизнес-логика регистрации, входа (с rate limiting), выхода и профиля."""
import re

import psycopg2.errors

import db
import rate_limit
import sessions
from router import ApiError
from sqlparts import full_name_sql
from validators import check_full_name, looks_like_phone, normalize_phone, require_phone, split_full_name

LOGIN_RE = re.compile(r"[\w.\-]{3,50}")
HAS_LETTER_RE = re.compile(r"[^\W\d_]")

MIN_PASSWORD = 6
MAX_PASSWORD_BYTES = 72
BAD_LOGIN_PASSWORD = "Неправильный логин или пароль"


def create_client(body):
    login = str(body.get("login") or "").strip()
    password = str(body.get("password") or "")
    password2 = str(body.get("password2") or "")

    if not login or not password or not password2 or not str(body.get("phone") or "").strip():
        raise ApiError(400, "Заполните логин, пароль, повтор пароля и телефон")
    if not LOGIN_RE.fullmatch(login) or not HAS_LETTER_RE.search(login):
        raise ApiError(
            400,
            "Логин: 3-50 символов, буквы, цифры, точка, дефис и подчёркивание, хотя бы одна буква",
        )
    if len(password) < MIN_PASSWORD:
        raise ApiError(400, f"Пароль должен быть не короче {MIN_PASSWORD} символов")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ApiError(400, "Пароль слишком длинный")
    if password != password2:
        raise ApiError(400, "Пароли не совпадают")

    phone = require_phone(body.get("phone"))
    last_name, first_name, patronymic = split_full_name(check_full_name(body.get("full_name")))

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


def register_user(body, client_ip):
    rate_limit.check("auth", client_ip)
    try:
        account = create_client(body)
    except ApiError:
        rate_limit.register_attempt("auth", client_ip)
        raise
    rate_limit.register_attempt("auth", client_ip)
    session_token, csrf_token = sessions.create(account["client_id"], account["login"])
    return account, session_token, csrf_token


def authenticate_user(body, client_ip):
    rate_limit.check("auth", client_ip)

    ident = str(body.get("login") or "").strip()
    password = str(body.get("password") or "")
    if not ident or not password:
        rate_limit.register_attempt("auth", client_ip)
        raise ApiError(400, "Введите логин или телефон и пароль")

    if looks_like_phone(ident):
        phone = normalize_phone(ident)
        if phone is None:
            rate_limit.register_attempt("auth", client_ip)
            raise ApiError(401, BAD_LOGIN_PASSWORD)
        account = db.fetch_one("SELECT client_id, login FROM client WHERE phone = %s", (phone,))
    else:
        account = db.fetch_one("SELECT client_id, login FROM client WHERE login = %s", (ident,))

    if account is None:
        rate_limit.register_attempt("auth", client_ip)
        raise ApiError(401, BAD_LOGIN_PASSWORD)

    check = db.fetch_one(
        "SELECT password_hash = crypt(%s, password_hash) AS ok FROM client WHERE client_id = %s",
        (password, account["client_id"]),
    )
    if not check or not check["ok"]:
        rate_limit.register_attempt("auth", client_ip)
        raise ApiError(401, BAD_LOGIN_PASSWORD)

    rate_limit.reset("auth", client_ip)
    session_token, csrf_token = sessions.create(account["client_id"], account["login"])
    return account, session_token, csrf_token


def logout_user(token):
    sessions.destroy(token)


def get_current_profile(user, token):
    if user is None:
        return None, False
    row = db.fetch_one(
        f"SELECT client_id, login, phone, {full_name_sql()} AS full_name FROM client WHERE client_id = %s",
        (user["client_id"],),
    )
    if row is None:
        sessions.destroy(token)
        return None, True
    return row, False


def update_profile(client_id, body):
    last_name, first_name, patronymic = split_full_name(check_full_name(body.get("full_name")))
    phone = require_phone(body.get("phone"))
    try:
        db.execute(
            "UPDATE client SET last_name = %s, first_name = %s, patronymic = %s, phone = %s "
            "WHERE client_id = %s",
            (last_name, first_name, patronymic, phone, client_id),
        )
    except psycopg2.errors.UniqueViolation:
        raise ApiError(409, "Этот номер телефона уже зарегистрирован")
