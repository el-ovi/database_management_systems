from router import route
from services import institution_service


@route("GET", "/api/my/institutions", auth=True)
def my_institutions(req):
    return {"institutions": institution_service.get_user_institutions(req.user["client_id"])}


@route("GET", "/api/my/role", auth=True)
def my_role(req):
    return {"role": institution_service.get_user_role(req.user["client_id"], req.int_arg("institution_id"))}


@route("POST", "/api/upload", auth=True)
def upload(req):
    return {"file": institution_service.upload_photo(req, req.body)}


@route("GET", "/api/city/search", auth=True)
def search_city(req):
    return {"cities": institution_service.search_cities(req.query.get("q"))}


@route("GET", "/api/city/suggest", auth=True)
def suggest_city(req):
    return institution_service.suggest_city(req.query.get("q"))


@route("POST", "/api/institution/save", auth=True)
def save_institution(req):
    return {"institution_id": institution_service.save_institution(req, req.body)}


@route("POST", "/api/institution/delete", auth=True)
def delete_institution(req):
    institution_service.delete_institution(req, req.body.get("institution_id"))
    return {"ok": True}
