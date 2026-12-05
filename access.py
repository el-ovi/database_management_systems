import db
from router import ApiError

DIRECTOR = "директор"
SYS_ADMIN = "системный администратор"
LOCAL_ADMIN = "локальный администратор"
CLEANER = "клининг"
ACCOUNTANT = "бухгалтер"


def role_in(client_id, institution_id):
    """Роль сотрудника в учреждении или None, если он там не работает."""
    row = db.fetch_one(
        "SELECT role FROM employee WHERE client_id = %s AND institution_id = %s",
        (client_id, institution_id),
    )
    return row["role"] if row else None


def require_role(req, institution_id, *roles):
    """Ошибка отсутствия роли"""
    user = req.require_user()
    role = role_in(user["client_id"], institution_id)
    if role is None or (roles and role not in roles):
        raise ApiError(403, "Недостаточно прав для этого действия")
    return role
