import db
import notifications
import pending
from router import ApiError, route


@route("GET", "/api/poll", auth=True)
def poll(req):
    """Запросы, которые ждут ответа текущего пользователя, и число непросмотренных уведомлений.
    Страницы спрашивают раз в несколько секунд."""
    items = []
    for item in pending.pending_for(req.user["client_id"]):
        items.append({"request_id": item["request_id"], "kind": item["kind"], **item["payload"]})
    unread = db.fetch_one(
        f"SELECT COUNT(*) AS n FROM notification n WHERE n.client_id = %s AND {notifications.ACTIVE_FILTER}",
        (req.user["client_id"],))
    return {"requests": items, "unread": unread["n"]}


@route("POST", "/api/poll/answer", auth=True)
def answer(req):
    done = pending.answer(str(req.body.get("request_id") or ""), req.user["client_id"], bool(req.body.get("accept")))
    if done is None:
        raise ApiError(404, "Запрос уже недействителен")
    return {"ok": True}
