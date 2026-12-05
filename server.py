import datetime
import decimal
import json
import time
import traceback
from http import cookies
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, quote, urlparse

import config
import db
import router
import sessions
from router import ApiError, Request


def _json_default(value):
    """Типы из БД, которых нет в стандартном JSON."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, datetime.datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M")
    raise TypeError(f"Нельзя преобразовать в JSON: {type(value)}")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=config.STATIC_DIR, **kwargs)

    # ---------- лог подключений ----------

    def log_message(self, fmt, *args):
        stamp = time.strftime("%H:%M:%S")
        print(f"[{stamp}] {self.client_address[0]} {fmt % args}")

    # ---------- статика ----------

    def list_directory(self, path):
        # Список файлов папок показывать не нужно
        self.send_error(404, "Not found")
        return None

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self.handle_api("GET", parsed)
            return
        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self.handle_api("POST", parsed)
        else:
            self.send_error(405, "Method not allowed")

    # ---------- API ----------

    def read_json_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        if length > config.MAX_BODY_BYTES:
            raise ApiError(413, "Слишком большой запрос")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Некорректный JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "Ожидался JSON-объект")
        return data

    def get_token(self):
        header = self.headers.get("Cookie")
        if not header:
            return None
        jar = cookies.SimpleCookie()
        try:
            jar.load(header)
        except cookies.CookieError:
            return None
        morsel = jar.get(config.SESSION_COOKIE)
        return morsel.value if morsel else None

    def handle_api(self, method, parsed):
        req = None
        try:
            entry = router.ROUTES.get((method, parsed.path))
            if entry is None:
                raise ApiError(404, "Такого метода нет")
            func, auth = entry

            token = self.get_token()
            user = sessions.get(token)
            query = dict(parse_qsl(parsed.query, keep_blank_values=True))
            body = self.read_json_body() if method == "POST" else {}
            req = Request(method, parsed.path, query, body, user, token)
            if auth:
                req.require_user()

            result = self.call_with_retry(func, req)
            if isinstance(result, router.FileResponse):
                self.send_file(result)
            else:
                self.send_json(200, result if result is not None else {"ok": True}, req)
        except ApiError as err:
            self.send_json(err.status, {"error": err.message}, req)
        except Exception as exc:
            # Подробности остаются в терминале, пользователю - понятный текст
            traceback.print_exc()
            known = db.translate_error(exc)
            if known:
                self.send_json(known[0], {"error": known[1]}, req)
            else:
                self.send_json(500, {"error": "Внутренняя ошибка сервера"}, req)

    @staticmethod
    def call_with_retry(func, req, attempts=3):
        """При взаимной блокировке или сбое сериализации транзакция уже откатилась,
        поэтому действие можно безопасно выполнить заново."""
        for attempt in range(attempts):
            try:
                return func(req)
            except db.RETRYABLE:
                if attempt == attempts - 1:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def send_file(self, file):
        """Скачиваемый файл. Имя передаётся и в простом виде, и в UTF-8 (RFC 5987)."""
        ascii_name = "".join(ch if ch.isascii() and ch not in '"\\;' else "_" for ch in file.filename)
        self.send_response(200)
        self.send_header("Content-Type", file.content_type)
        self.send_header("Content-Length", str(len(file.data)))
        self.send_header("Content-Disposition",
                         f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(file.filename)}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(file.data)

    def send_json(self, status, data, req=None):
        payload = json.dumps(data, ensure_ascii=False, default=_json_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        if req is not None and req.new_token:
            max_age = config.SESSION_TTL_HOURS * 3600
            self.send_header(
                "Set-Cookie",
                f"{config.SESSION_COOKIE}={req.new_token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}",
            )
        elif req is not None and req.drop_cookie:
            self.send_header(
                "Set-Cookie",
                f"{config.SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0",
            )
        self.end_headers()
        self.wfile.write(payload)


def create_server():
    return ThreadingHTTPServer(("0.0.0.0", config.PORT), Handler)
