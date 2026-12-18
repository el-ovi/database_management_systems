"""Бизнес-логика управления персоналом учреждения."""
import psycopg2.errors

import access
import config
import db
import notifications
import pending
from router import ApiError
from services import auth_service
from sqlparts import full_name_sql
from validators import check_full_name, normalize_phone_prefix, require_phone, split_full_name

ASSIGNABLE_ROLES = [access.SYS_ADMIN, access.LOCAL_ADMIN, access.CLEANER, access.ACCOUNTANT]


def _institution_id(body):
    try:
        return int(body.get("institution_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Не указано учреждение")


def get_staff_list(req, inst_id):
    access.require_role(req, inst_id, access.DIRECTOR)
    sql = f"""
        SELECT e.employee_id, e.role, {full_name_sql('c.')} AS full_name, c.login
          FROM employee e
          JOIN client c ON c.client_id = e.client_id
         WHERE e.institution_id = %s
         ORDER BY CASE e.role WHEN 'директор' THEN 0 ELSE 1 END, e.employee_id
    """
    return {"staff": db.fetch_all(sql, (inst_id,)), "roles": ASSIGNABLE_ROLES}


def search_clients_by_phone(req, inst_id, raw_phone):
    access.require_role(req, inst_id, access.DIRECTOR)
    prefix = normalize_phone_prefix(raw_phone)
    if prefix is None:
        return {"prefix": None, "clients": []}
    if len(prefix) - 1 < config.MIN_PHONE_SEARCH_DIGITS:
        return {
            "prefix": prefix,
            "clients": [],
            "too_short": True,
            "min_digits": config.MIN_PHONE_SEARCH_DIGITS,
        }
    rows = db.fetch_all(
        f"""
        SELECT c.client_id, c.phone, c.login, {full_name_sql('c.')} AS full_name,
               EXISTS (SELECT 1 FROM employee e
                        WHERE e.client_id = c.client_id AND e.institution_id = %s) AS is_employee
          FROM client c
         WHERE c.phone LIKE %s
         ORDER BY c.phone
         LIMIT 30
        """,
        (inst_id, prefix + "%"),
    )
    return {"prefix": prefix, "clients": rows}


def _request_info(inst_id):
    return db.fetch_one(
        f"""
        SELECT i.name AS institution_name, COALESCE({full_name_sql('c.')}, c.login) AS director_name
          FROM institution i
          JOIN employee e ON e.institution_id = i.institution_id AND e.role = 'директор'
          JOIN client c ON c.client_id = e.client_id
         WHERE i.institution_id = %s
        """,
        (inst_id,),
    )


def register_staff_member(req, body):
    inst_id = _institution_id(body)
    access.require_role(req, inst_id, access.DIRECTOR)
    client = auth_service.create_client(body)
    full_name = check_full_name(body.get("full_name"))
    info = _request_info(inst_id)
    rid = pending.create(
        "staff",
        client["client_id"],
        req.user["client_id"],
        inst_id,
        {
            "director_name": info["director_name"],
            "institution_name": info["institution_name"],
            "target_full_name": full_name,
        },
    )
    pending.answer(rid, client["client_id"], True)
    return {"request_id": rid, "phone": require_phone(body.get("phone")), "full_name": full_name}


def request_staff_consent(req, body):
    inst_id = _institution_id(body)
    access.require_role(req, inst_id, access.DIRECTOR)
    phone = require_phone(body.get("phone"))

    target = db.fetch_one(
        f"SELECT client_id, {full_name_sql()} AS full_name FROM client WHERE phone = %s",
        (phone,),
    )
    if target is None:
        raise ApiError(404, "Пользователя с таким номером не существует")
    if target["client_id"] == req.user["client_id"]:
        raise ApiError(400, "Нельзя добавить самого себя")
    already = db.fetch_one(
        "SELECT 1 AS ok FROM employee WHERE client_id = %s AND institution_id = %s",
        (target["client_id"], inst_id),
    )
    if already:
        raise ApiError(409, "Этот пользователь уже работает в учреждении")

    info = _request_info(inst_id)
    rid = pending.create(
        "staff",
        target["client_id"],
        req.user["client_id"],
        inst_id,
        {
            "director_name": info["director_name"],
            "institution_name": info["institution_name"],
            "target_full_name": target["full_name"],
        },
    )
    return {"request_id": rid, "ttl": config.PENDING_TTL_SECONDS}


def _own_request(req, request_id):
    found = pending.get(request_id)
    if found is None or found["from_client_id"] != req.user["client_id"] or found["kind"] != "staff":
        raise ApiError(404, "Запрос не найден")
    return found


def get_staff_request_status(req, request_id):
    found = _own_request(req, request_id)
    result = {"status": found["status"]}
    if found["status"] == "granted":
        result["full_name"] = found["payload"]["target_full_name"]
    return result


def cancel_staff_request(req, request_id):
    pending.cancel(str(request_id or ""), req.user["client_id"])


def add_staff_member(req, body):
    found = _own_request(req, str(body.get("request_id") or ""))
    if found["status"] != "granted":
        raise ApiError(409, "Клиент ещё не дал согласие или запрос устарел")
    inst_id = found["institution_id"]
    access.require_role(req, inst_id, access.DIRECTOR)

    role = body.get("role")
    if role not in ASSIGNABLE_ROLES:
        raise ApiError(400, "Выберите роль из списка")
    last_name, first_name, patronymic = split_full_name(check_full_name(body.get("full_name")))

    try:
        with db.transaction() as cur:
            cur.execute(
                "INSERT INTO employee (client_id, institution_id, role) VALUES (%s, %s, %s)",
                (found["to_client_id"], inst_id, role),
            )
            if last_name:
                cur.execute(
                    "UPDATE client SET last_name = %s, first_name = %s, patronymic = %s "
                    "WHERE client_id = %s AND last_name IS NULL",
                    (last_name, first_name, patronymic, found["to_client_id"]),
                )
            notifications.send(cur, [found["to_client_id"]], "staff_added", institution_id=inst_id, role=role)
    except psycopg2.errors.UniqueViolation:
        raise ApiError(409, "Этот пользователь уже работает в учреждении")
    pending.consume(found["request_id"])


def delete_staff_member(req, raw_employee_id):
    try:
        employee_id = int(raw_employee_id)
    except (TypeError, ValueError):
        raise ApiError(400, "Не указан сотрудник")
    with db.transaction() as cur:
        cur.execute(
            "SELECT institution_id, client_id, role FROM employee WHERE employee_id = %s FOR UPDATE",
            (employee_id,),
        )
        emp = cur.fetchone()
        if emp is None:
            raise ApiError(404, "Сотрудник не найден")
        access.require_role(req, emp["institution_id"], access.DIRECTOR)
        if emp["role"] == access.DIRECTOR:
            raise ApiError(400, "Директора удалить нельзя")
        cur.execute("DELETE FROM employee WHERE employee_id = %s", (employee_id,))
        notifications.send(
            cur,
            [emp["client_id"]],
            "staff_removed",
            institution_id=emp["institution_id"],
            role=emp["role"],
        )
