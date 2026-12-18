from router import route
from services import public_service


@route("GET", "/api/cities")
def cities(req):
    return public_service.get_cities()


@route("GET", "/api/institutions")
def institutions(req):
    return {"institutions": public_service.get_institutions_by_city(req.arg("city"))}


@route("GET", "/api/institution")
def institution(req):
    return public_service.get_institution_details(req.int_arg("id"), req.user)


@route("GET", "/api/rooms")
def rooms(req):
    return {"rooms": public_service.get_institution_rooms(req.int_arg("institution_id"))}


@route("GET", "/api/day_bookings")
def day_bookings(req):
    return public_service.get_day_bookings(req.int_arg("room_id"), req.arg("date"))


@route("GET", "/api/booked_days")
def booked_days(req):
    days = public_service.get_booked_days(
        req.int_arg("room_id"),
        req.arg("month"),
        include_history=(req.query.get("history") == "1"),
    )
    return {"days": days}


@route("GET", "/api/reviews")
def reviews(req):
    return {
        "reviews": public_service.get_reviews(
            req.int_arg("institution_id"),
            req.int_arg("limit", required=False),
        )
    }


@route("POST", "/api/reviews", auth=True)
def add_review(req):
    public_service.add_review(req.user["client_id"], req.body)
    return {"ok": True}
