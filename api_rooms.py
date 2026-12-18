from router import route
from services import room_service


@route("POST", "/api/room/save", auth=True)
def save_room(req):
    return {"room_id": room_service.save_room(req, req.body)}


@route("POST", "/api/room/delete", auth=True)
def delete_room(req):
    room_service.delete_room(req, req.body.get("room_id"))
    return {"ok": True}
