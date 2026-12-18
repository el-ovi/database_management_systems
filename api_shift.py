from router import route
from services import shift_service


@route("GET", "/api/shift/rooms", auth=True)
def shift_rooms(req):
    return {"rooms": shift_service.get_shift_rooms(req, req.int_arg("institution_id"))}


@route("GET", "/api/shift/bookings", auth=True)
def shift_bookings(req):
    return {"bookings": shift_service.get_shift_bookings(req, req.int_arg("institution_id"))}


@route("POST", "/api/booking/activate", auth=True)
def activate_booking(req):
    return {"mode": shift_service.activate_booking(req, req.body.get("booking_id"))}


@route("POST", "/api/booking/complete", auth=True)
def complete_booking(req):
    shift_service.complete_booking_checkin(req, req.body.get("booking_id"))
    return {"ok": True}


@route("POST", "/api/room/ready", auth=True)
def room_ready(req):
    shift_service.mark_room_ready(req, req.body.get("room_id"))
    return {"ok": True}


@route("GET", "/api/cleaning", auth=True)
def cleaning(req):
    return {"rooms": shift_service.get_cleaning_rooms(req, req.int_arg("institution_id"))}


@route("GET", "/api/shift/day", auth=True)
def room_day(req):
    return shift_service.get_room_day_schedule(req, req.int_arg("room_id"), req.arg("date"))


@route("POST", "/api/booking/cancel", auth=True)
def cancel_booking(req):
    shift_service.cancel_booking_by_staff(req, req.body.get("booking_id"))
    return {"ok": True}


@route("POST", "/api/booking/finish", auth=True)
def finish_booking(req):
    shift_service.finish_booking_early(req, req.body.get("booking_id"))
    return {"ok": True}
