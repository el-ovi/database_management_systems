import db
import notifications
from router import ApiError, route


def _id(body):
    try:
        return int(body.get("notification_id"))
    except (TypeError, ValueError):
        raise ApiError(400, "Не указано уведомление")


@route("GET", "/api/notifications", auth=True)
def notifications_list(req):
    """Актуальные уведомления: название и время отправки, сначала новые."""
    rows = db.fetch_all(
        f"""
        SELECT {notifications.NOTE_COLUMNS}
        {notifications.NOTE_FROM}
         WHERE n.client_id = %s AND {notifications.ACTIVE_FILTER}
         ORDER BY n.created_at DESC, n.notification_id DESC
        """,
        (req.user["client_id"],))
    return {"notifications": [
        {"notification_id": row["notification_id"], "title": notifications.render(row)[0],
         "created_at": row["created_at"]} for row in rows]}


@route("POST", "/api/notifications/open", auth=True)
def open_notification(req):
    """Открытие уведомления.

    Обычное уведомление помечается просмотренным. Уведомления с действием
    (подтвердить бронь, оценить визит) остаются в списке, пока на них не ответят:
    в ответе приходят данные для окна, которое нужно показать.
    """
    note_id = _id(req.body)
    client_id = req.user["client_id"]
    now = db.now()
    note = db.fetch_one(
        f"""
        SELECT {notifications.NOTE_COLUMNS},
               b.status AS booking_status, b.total_price, b.end_time > %(now)s AS not_over,
               (b.client_id IS NOT NULL) AS booking_has_account,
               r.institution_id AS booking_institution_id, r.institution_id,
               c.phone AS client_phone,
               EXISTS (SELECT 1 FROM review rv
                        WHERE rv.institution_id = r.institution_id AND rv.client_id = n.client_id) AS reviewed
        {notifications.NOTE_FROM}
          JOIN client c ON c.client_id = n.client_id
         WHERE n.notification_id = %(id)s AND n.client_id = %(client)s
        """,
        {"now": now, "id": note_id, "client": client_id})
    if note is None:
        raise ApiError(404, "Уведомление не найдено")
    title, message = notifications.render(note)

    if note["kind"] not in notifications.ACTION_KINDS:
        db.execute(
            "UPDATE notification SET viewed_at = COALESCE(viewed_at, %s) WHERE notification_id = %s",
            (now, note_id))
        result = {"kind": note["kind"], "title": title, "message": message,
                  "created_at": note["created_at"]}
        if note["kind"] == "booking_request":
            # Локальный администратор может ответить на запрос прямо из уведомления
            result.update(booking_id=note["booking_id"], booking_status=note["booking_status"],
                          has_account=note["booking_has_account"])
        return result

    # Уведомления с действием: проверяем, что на них ещё можно ответить
    actual = note["viewed_at"] is None and (
        (note["kind"] == "booking_confirm" and note["booking_status"] == "создана" and note["not_over"])
        or (note["kind"] == "review" and not note["reviewed"]))
    if not actual:
        # Ответ уже не нужен (бронь отменена, отзыв оставлен): убираем уведомление из списка
        db.execute("UPDATE notification SET viewed_at = COALESCE(viewed_at, %s) WHERE notification_id = %s",
                   (now, note_id))
        raise ApiError(409, "Это уведомление уже неактуально")

    result = {"kind": note["kind"], "title": title, "message": message,
              "created_at": note["created_at"], "institution_id": note["institution_id"],
              "institution_name": note["institution_name"]}
    if note["kind"] == "booking_confirm":
        result.update(room_name=note["room_name"], room_number=note["room_number"],
                      total_price=note["total_price"], start_time=note["start_time"],
                      end_time=note["end_time"], phone=note["client_phone"])
    return result


@route("POST", "/api/notifications/answer", auth=True)
def answer_confirmation(req):
    """Ответ клиента в окне подтверждения брони: подтвердить или отменить бронь."""
    note_id = _id(req.body)
    accept = bool(req.body.get("accept"))
    client_id = req.user["client_id"]
    now = db.now()
    changed = None

    with db.transaction() as cur:
        cur.execute(
            "SELECT booking_id FROM notification "
            "WHERE notification_id = %s AND client_id = %s AND kind = 'booking_confirm' AND viewed_at IS NULL "
            "FOR UPDATE",
            (note_id, client_id))
        note = cur.fetchone()
        if note is None:
            raise ApiError(404, "Запрос уже недействителен: на него ответили или бронь изменилась")

        if accept:
            cur.execute(
                "UPDATE booking SET status = 'активна' "
                "WHERE booking_id = %s AND client_id = %s AND status = 'создана' AND end_time > %s "
                "RETURNING room_id",
                (note["booking_id"], client_id, now))
        else:
            cur.execute(
                "UPDATE booking SET status = 'отменена' "
                "WHERE booking_id = %s AND client_id = %s AND status = 'создана' "
                "RETURNING room_id",
                (note["booking_id"], client_id))
        changed = cur.fetchone()

        # Запрос закрывается в любом случае, иначе он остался бы в списке навсегда
        cur.execute("UPDATE notification SET viewed_at = %s WHERE notification_id = %s", (now, note_id))
        if changed is not None and not accept:
            notifications.tell_admins_cancelled(cur, note["booking_id"])

    if changed is None:
        raise ApiError(409, "Эту бронь уже нельзя подтвердить: она отменена или её время прошло")
    return {"ok": True, "status": "активна" if accept else "отменена"}
