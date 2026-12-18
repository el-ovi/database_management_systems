from router import route
from services import staff_service


@route("GET", "/api/staff", auth=True)
def staff_list(req):
    return staff_service.get_staff_list(req, req.int_arg("institution_id"))


@route("GET", "/api/clients/search", auth=True)
def search_clients(req):
    return staff_service.search_clients_by_phone(
        req,
        req.int_arg("institution_id"),
        req.arg("phone", required=False),
    )


@route("POST", "/api/staff/register", auth=True)
def staff_register(req):
    return staff_service.register_staff_member(req, req.body)


@route("POST", "/api/staff/request", auth=True)
def staff_request(req):
    return staff_service.request_staff_consent(req, req.body)


@route("GET", "/api/staff/request/status", auth=True)
def staff_request_status(req):
    return staff_service.get_staff_request_status(req, req.arg("id"))


@route("POST", "/api/staff/request/cancel", auth=True)
def staff_request_cancel(req):
    staff_service.cancel_staff_request(req, req.body.get("request_id"))
    return {"ok": True}


@route("POST", "/api/staff/add", auth=True)
def staff_add(req):
    staff_service.add_staff_member(req, req.body)
    return {"ok": True}


@route("POST", "/api/staff/delete", auth=True)
def staff_delete(req):
    staff_service.delete_staff_member(req, req.body.get("employee_id"))
    return {"ok": True}
