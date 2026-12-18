from router import route
from services import auth_service, booking_service


@route("GET", "/api/my/bookings", auth=True)
def my_bookings(req):
    return {"bookings": booking_service.get_client_bookings(req.user["client_id"])}


@route("POST", "/api/my/bookings/cancel", auth=True)
def cancel_my_booking(req):
    booking_service.cancel_client_booking(req.user["client_id"], req.body.get("booking_id"))
    return {"ok": True}


@route("POST", "/api/me/update", auth=True)
def update_me(req):
    auth_service.update_profile(req.user["client_id"], req.body)
    return {"ok": True}
