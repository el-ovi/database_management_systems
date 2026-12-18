from router import route
from services import booking_service


@route("POST", "/api/bookings", auth=True)
def create_booking(req):
    return booking_service.create_booking(req, req.body)
