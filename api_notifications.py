from router import route
from services import notification_service


@route("GET", "/api/notifications", auth=True)
def notifications_list(req):
    return {"notifications": notification_service.list_active_notifications(req.user["client_id"])}


@route("POST", "/api/notifications/open", auth=True)
def open_notification(req):
    return notification_service.open_notification(req.user["client_id"], req.body.get("notification_id"))


@route("POST", "/api/notifications/answer", auth=True)
def answer_confirmation(req):
    status = notification_service.answer_confirmation(
        req.user["client_id"],
        req.body.get("notification_id"),
        req.body.get("accept"),
    )
    return {"ok": True, "status": status}
