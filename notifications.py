"""Уведомления пользователям.

В таблице notification хранятся только вид уведомления и ссылки на бронь или учреждение.
Текст (название и сообщение) собирается функцией render() из текущих данных брони, комнаты,
учреждения и клиента, поэтому ни одно значение не хранится дважды.
"""
import db

# Уведомления, на которые нужно ответить: они остаются в списке, пока ответа нет
ACTION_KINDS = ("booking_confirm", "review")

# Уведомление считается актуальным (попадает в список и в счётчик), если оно не просмотрено
# и, для видов с действием, на него ещё можно ответить:
#   booking_confirm - бронь всё ещё ждёт подтверждения («создана»);
#   review          - клиент ещё не оставил отзыв об этом учреждении.
# Алиас таблицы уведомлений в запросе должен называться n.
ACTIVE_FILTER = """
    n.viewed_at IS NULL
    AND (
        n.kind NOT IN ('booking_confirm', 'review')
        OR (n.kind = 'booking_confirm'
            AND EXISTS (SELECT 1 FROM booking b
                         WHERE b.booking_id = n.booking_id AND b.status = 'создана'))
        OR (n.kind = 'review'
            AND NOT EXISTS (SELECT 1
                              FROM booking b
                              JOIN room r ON r.room_id = b.room_id
                              JOIN review rv ON rv.institution_id = r.institution_id
                                            AND rv.client_id = n.client_id
                             WHERE b.booking_id = n.booking_id))
    )
"""

# Данные, из которых собирается текст уведомления
NOTE_COLUMNS = """
    n.notification_id, n.kind, n.created_at, n.viewed_at, n.booking_id, n.role,
    b.start_time, b.end_time, b.contact_name, b.contact_phone,
    bc.login AS client_login,
    r.name AS room_name, r.number AS room_number,
    COALESCE(bi.name, ni.name, n.institution_name) AS institution_name
"""
NOTE_FROM = """
    FROM notification n
    LEFT JOIN booking b ON b.booking_id = n.booking_id
    LEFT JOIN client bc ON bc.client_id = b.client_id
    LEFT JOIN room r ON r.room_id = b.room_id
    LEFT JOIN institution bi ON bi.institution_id = r.institution_id
    LEFT JOIN institution ni ON ni.institution_id = n.institution_id
"""


def fmt_range(start, end):
    """Период брони для текста уведомления: дата пишется один раз, если сутки совпадают."""
    first = start.strftime("%d.%m.%Y %H:%M")
    second = end.strftime("%d.%m.%Y %H:%M")
    return f"{first} - {second[11:]}" if first[:10] == second[:10] else f"{first} - {second}"


def render(row):
    """Название и текст уведомления по его виду и данным из NOTE_COLUMNS."""
    kind = row["kind"]
    inst = row.get("institution_name")
    if kind.startswith("booking_") or kind in ("review", "cleaning_needed"):
        room = f"{row['room_name']} №{row['room_number']}"
        period = fmt_range(row["start_time"], row["end_time"])

    if kind == "booking_request":
        who = row["contact_name"] or row["client_login"] or "клиент без учётной записи"
        return (f"Получен запрос на бронь в {inst}",
                f"Комната: {room}\nВремя брони: {period}\nКлиент: {who}, {row['contact_phone']}")
    if kind == "booking_confirm":
        return (f"Подтвердите бронь в {inst}",
                f"Комната: {room}\nВремя брони: {period}\n"
                "Откройте уведомление, чтобы подтвердить или отменить бронь.")
    if kind == "booking_cancelled_by_client":
        return "Бронь отменена", f"{room}\n{period}"
    if kind == "booking_cancelled_by_admin":
        return ("Ваша бронь отменена",
                f"Учреждение: {inst}\nКомната: {room}\nВремя брони: {period}")
    if kind == "booking_expired":
        return "Бронь отменена", f"Вы не подтвердили бронь вовремя.\nВремя брони: {period}"
    if kind == "review":
        return (f"Оцените ваш визит в {inst}",
                "Расскажите, как всё прошло: поставьте оценку от 1 до 5 и напишите отзыв.")
    if kind == "cleaning_needed":
        return (f"В учреждении {inst} комната номер {row['room_number']} требует уборки",
                f"Комната: {room}\nУчреждение: {inst}")
    if kind == "staff_added":
        return "Вы добавлены сотрудником", f"Учреждение: {inst}\nРоль: {row['role']}"
    if kind == "staff_removed":
        return "Вы удалены из сотрудников", f"Учреждение: {inst}\nРоль: {row['role']}"
    if kind == "institution_deleted":
        return ("Учреждение удалено",
                f"Директор удалил учреждение «{inst}». Ваша роль в нём прекращена.")
    return "Уведомление", ""


def send(cur, client_ids, kind, booking_id=None, institution_id=None, role=None, institution_name=None):
    """Отправляет уведомление каждому пользователю из списка (повторы отбрасываются).

    Какие из ссылок нужны, определяет вид уведомления (проверяется ограничением в БД).
    Принимает курсор открытой транзакции, поэтому уведомление появляется только
    вместе с действием, о котором сообщает.
    """
    sent_at = db.now()
    for client_id in sorted({cid for cid in client_ids if cid is not None}):
        cur.execute(
            "INSERT INTO notification (client_id, kind, booking_id, institution_id, role, "
            "institution_name, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (client_id, kind, booking_id, institution_id, role, institution_name, sent_at))


def local_admins(cur, institution_id):
    """Идентификаторы локальных администраторов учреждения."""
    cur.execute(
        "SELECT client_id FROM employee WHERE institution_id = %s AND role = 'локальный администратор'",
        (institution_id,))
    return [row["client_id"] for row in cur.fetchall()]


def close_confirmations(cur, booking_id):
    """Бронь отменена или обработана: просьба подтвердить её больше не нужна."""
    cur.execute(
        "UPDATE notification SET viewed_at = %s "
        "WHERE kind = 'booking_confirm' AND booking_id = %s AND viewed_at IS NULL",
        (db.now(), booking_id))


def tell_admins_cancelled(cur, booking_id):
    """Локальные администраторы узнают, что клиент отменил бронь (её время освободилось)."""
    cur.execute(
        "SELECT r.institution_id FROM booking b JOIN room r ON r.room_id = b.room_id WHERE b.booking_id = %s",
        (booking_id,))
    room = cur.fetchone()
    send(cur, local_admins(cur, room["institution_id"]), "booking_cancelled_by_client", booking_id=booking_id)


def request_cleaning(cur, booking_id):
    """Комната после брони перешла на уборку: об этом узнают сотрудники клининга учреждения."""
    cur.execute(
        """
        SELECT e.client_id
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
          JOIN employee e ON e.institution_id = r.institution_id AND e.role = 'клининг'
         WHERE b.booking_id = %s
        """,
        (booking_id,))
    send(cur, [row["client_id"] for row in cur.fetchall()], "cleaning_needed", booking_id=booking_id)


def request_review(cur, booking_id):
    """После окончания брони просит клиента оценить визит.

    Уведомление не отправляется, если клиент без учётной записи, уже оставил отзыв
    об этом учреждении или такая просьба у него уже ждёт ответа.
    """
    cur.execute(
        """
        SELECT b.client_id, r.institution_id
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
         WHERE b.booking_id = %s
        """,
        (booking_id,))
    row = cur.fetchone()
    if row is None or row["client_id"] is None:
        return False
    cur.execute("SELECT 1 AS done FROM review WHERE institution_id = %s AND client_id = %s",
                (row["institution_id"], row["client_id"]))
    if cur.fetchone():
        return False
    cur.execute(
        """
        SELECT 1 AS waiting
          FROM notification n
          JOIN booking b ON b.booking_id = n.booking_id
          JOIN room r ON r.room_id = b.room_id
         WHERE n.client_id = %s AND n.kind = 'review' AND n.viewed_at IS NULL
           AND r.institution_id = %s
        """,
        (row["client_id"], row["institution_id"]))
    if cur.fetchone():
        return False
    send(cur, [row["client_id"]], "review", booking_id=booking_id)
    return True
