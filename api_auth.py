from router import route
from services import auth_service


def _attach_session(req, account, session_token, csrf_token):
    req.new_token = session_token
    req.new_csrf_token = csrf_token
    return {"user": {"client_id": account["client_id"], "login": account["login"]}}


@route("POST", "/api/register", csrf=False)
def register(req):
    account, session_token, csrf_token = auth_service.register_user(req.body, req.client_ip)
    return _attach_session(req, account, session_token, csrf_token)


@route("POST", "/api/login", csrf=False)
def login(req):
    account, session_token, csrf_token = auth_service.authenticate_user(req.body, req.client_ip)
    return _attach_session(req, account, session_token, csrf_token)


@route("POST", "/api/logout", csrf=True)
def logout(req):
    auth_service.logout_user(req.token)
    req.drop_cookie = True
    return {"ok": True}


@route("GET", "/api/me")
def me(req):
    profile, drop_cookie = auth_service.get_current_profile(req.user, req.token)
    if drop_cookie:
        req.drop_cookie = True
    return {"user": profile}
