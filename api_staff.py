import psycopg2.errors

import access
import api_auth
import config
import db
import notifications
import pending
from router import ApiError, route
from sqlparts import full_name_sql
from validators import check_full_name, normalize_phone_prefix, require_phone, split_full_name

# Роли, которые директор может назначить (директор у учреждения один - его создатель)
ASSIGNABLE_ROLES = [access.SYS_ADMIN, access.LOCAL_ADMIN, access.CLEANER, access.ACCOUNTANT]


def _institution_id(body):
    try:
        return int(body.get("institution_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Не указано учреждение")


@route("GET", "/api/staff", auth=True)
def staff_list(req):
    inst_id = req.int_arg("institution_id")
    access.require_role(req, inst_id, access.DIRECTOR)
    sql = f"""
        SELECT e.employee_id, e.role, {full_name_sql('c.')} AS full_name, c.login
          FROM employee e
          JOIN client c ON c.client_id = e.client_id
         WHERE e.institution_id = %s
         ORDER BY CASE e.role WHEN 'директор' THEN 0 ELSE 1 END, e.employee_id
    """
    return {"staff": db.fetch_all(sql, (inst_id,)), "roles": ASSIGNABLE_ROLES}


@route("GET", "/api/clients/search", auth=True)
def search_clients(req):
    """Поиск клиентов по началу номера телефона (для окна добавления сотрудника).

    Плюс в начале дописывается сам. Ищутся только номера, начинающиеся с введённого,
    поэтому +7900123 найдёт +79001234567, но не +79871234567. Поиск выполняется,
    когда введено не меньше MIN_PHONE_SEARCH_DIGITS (7) цифр.
    """
    inst_id = req.int_arg("institution_id")
    access.require_role(req, inst_id, access.DIRECTOR)
    prefix = normalize_phone_prefix(req.arg("phone", required=False))
    if prefix is None:
        return {"prefix": None, "clients": []}
    # Защита данных: по короткому началу номера (меньше MIN_PHONE_SEARCH_DIGITS цифр) базу не просматриваем,
    # иначе можно было бы по очереди перебрать номера и имена пользователей
    if len(prefix) - 1 < config.MIN_PHONE_SEARCH_DIGITS:
        return {"prefix": prefix, "clients": [], "too_short": True, "min_digits": config.MIN_PHONE_SEARCH_DIGITS}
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
        (inst_id, prefix + "%"))
    return {"prefix": prefix, "clients": rows}


def _request_info(inst_id):
    """Название учреждения и имя его директора для текста запроса. Директора ищем по роли."""
    return db.fetch_one(
        f"""
        SELECT i.name AS institution_name, COALESCE({full_name_sql('c.')}, c.login) AS director_name
          FROM institution i
          JOIN employee e ON e.institution_id = i.institution_id AND e.role = 'директор'
          JOIN client c ON c.client_id = e.client_id
         WHERE i.institution_id = %s
        """,
        (inst_id,))


@route("POST", "/api/staff/register", auth=True)
def staff_register(req):
    """Директор регистрирует нового пользователя прямо из окна добавления сотрудника.

    Вход в его аккаунт не выполняется. Согласие на использование данных для этой учётной
    записи считается данным (её создал сам директор), поэтому сразу можно выбирать роль.
    """
    user = req.user
    inst_id = _institution_id(req.body)
    access.require_role(req, inst_id, access.DIRECTOR)
    client = api_auth.create_client(req.body)
    full_name = check_full_name(req.body.get("full_name"))
    info = _request_info(inst_id)
    rid = pending.create(
        "staff", client["client_id"], user["client_id"], inst_id,
        {"director_name": info["director_name"], "institution_name": info["institution_name"],
         "target_full_name": full_name})
    pending.answer(rid, client["client_id"], True)
    return {"request_id": rid, "phone": require_phone(req.body.get("phone")), "full_name": full_name}


@route("POST", "/api/staff/request", auth=True)
def staff_request(req):
    """Шаг 1 добавления сотрудника: по телефону находим клиента и просим у него согласие."""
    user = req.user
    inst_id = _institution_id(req.body)
    access.require_role(req, inst_id, access.DIRECTOR)
    phone = require_phone(req.body.get("phone"))

    target = db.fetch_one(
        f"SELECT client_id, {full_name_sql()} AS full_name FROM client WHERE phone = %s", (phone,))
    if target is None:
        raise ApiError(404, "Пользователя с таким номером не существует")
    if target["client_id"] == user["client_id"]:
        raise ApiError(400, "Нельзя добавить самого себя")
    already = db.fetch_one(
        "SELECT 1 AS ok FROM employee WHERE client_id = %s AND institution_id = %s",
        (target["client_id"], inst_id),
    )
    if already:
        raise ApiError(409, "Этот пользователь уже работает в учреждении")

    # Имя директора и название учреждения для текста запроса: директора ищем по роли
    info = _request_info(inst_id)
    rid = pending.create(
        "staff", target["client_id"], user["client_id"], inst_id,
        {"director_name": info["director_name"], "institution_name": info["institution_name"],
         "target_full_name": target["full_name"]},
    )
    return {"request_id": rid, "ttl": config.PENDING_TTL_SECONDS}


def _own_request(req, request_id):
    found = pending.get(request_id)
    if found is None or found["from_client_id"] != req.user["client_id"] or found["kind"] != "staff":
        raise ApiError(404, "Запрос не найден")
    return found


@route("GET", "/api/staff/request/status", auth=True)
def staff_request_status(req):
    found = _own_request(req, req.arg("id"))
    result = {"status": found["status"]}
    if found["status"] == "granted":
        result["full_name"] = found["payload"]["target_full_name"]
    return result


@route("POST", "/api/staff/request/cancel", auth=True)
def staff_request_cancel(req):
    pending.cancel(str(req.body.get("request_id") or ""), req.user["client_id"])
    return {"ok": True}


@route("POST", "/api/staff/add", auth=True)
def staff_add(req):
    """Шаг 2: клиент согласился, директор выбрал роль и подтвердил добавление."""
    found = _own_request(req, str(req.body.get("request_id") or ""))
    if found["status"] != "granted":
        raise ApiError(409, "Клиент ещё не дал согласие или запрос устарел")
    inst_id = found["institution_id"]
    access.require_role(req, inst_id, access.DIRECTOR)

    role = req.body.get("role")
    if role not in ASSIGNABLE_ROLES:
        raise ApiError(400, "Выберите роль из списка")
    last_name, first_name, patronymic = split_full_name(check_full_name(req.body.get("full_name")))

    try:
        with db.transaction() as cur:
            cur.execute(
                "INSERT INTO employee (client_id, institution_id, role) VALUES (%s, %s, %s)",
                (found["to_client_id"], inst_id, role),
            )
            # ФИО записываем только если у клиента оно не заполнено: чужое имя директор не меняет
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
    return {"ok": True}


@route("POST", "/api/staff/delete", auth=True)
def staff_delete(req):
    try:
        employee_id = int(req.body.get("employee_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Не указан сотрудник")
    emp = db.fetch_one(
        "SELECT institution_id, client_id, role FROM employee WHERE employee_id = %s", (employee_id,))
    if emp is None:
        raise ApiError(404, "Сотрудник не найден")
    access.require_role(req, emp["institution_id"], access.DIRECTOR)
    if emp["role"] == access.DIRECTOR:
        raise ApiError(400, "Директора удалить нельзя")
    with db.transaction() as cur:
        cur.execute("DELETE FROM employee WHERE employee_id = %s", (employee_id,))
        notifications.send(cur, [emp["client_id"]], "staff_removed",
                           institution_id=emp["institution_id"], role=emp["role"])
    return {"ok": True}
