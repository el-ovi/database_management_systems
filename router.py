"""Реестр маршрутов /api/...

Модули api_*.py регистрируют обработчики декоратором @route, сервер
(server.py) находит нужный обработчик по методу и пути.
"""

ROUTES = {}


class ApiError(Exception):
    """Ошибка, которую нужно показать пользователю (статус + текст)."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class FileResponse:
    """Ответ обработчика в виде файла (отчёты). Сервер отдаст его как скачиваемый документ."""

    def __init__(self, filename, content_type, data):
        self.filename = filename
        self.content_type = content_type
        self.data = data


class Request:
    def __init__(self, method, path, query, body, user, token):
        self.method = method
        self.path = path
        self.query = query        # {"имя": "значение"}
        self.body = body          # разобранный JSON или {}
        self.user = user          # {"client_id": ..., "login": ...} или None
        self.token = token        # токен текущей сессии или None
        self.new_token = None     # если задан - сервер выставит cookie
        self.drop_cookie = False  # если True - сервер удалит cookie

    def require_user(self):
        if self.user is None:
            raise ApiError(401, "Нужно войти в аккаунт")
        return self.user

    def arg(self, name, required=True):
        """Параметр из query-строки."""
        value = self.query.get(name)
        if required and (value is None or value == ""):
            raise ApiError(400, f"Не указан параметр {name}")
        return value

    def int_arg(self, name, required=True):
        value = self.arg(name, required)
        if value is None or value == "":
            return None
        try:
            return int(value)
        except ValueError:
            raise ApiError(400, f"Параметр {name} должен быть числом")


def route(method, path, auth=False):
    """Регистрирует функцию как обработчик API.

    auth=True - перед вызовом сервер проверит, что пользователь вошёл.
    Функция принимает Request и возвращает данные для JSON-ответа.
    """
    def decorator(func):
        ROUTES[(method, path)] = (func, auth)
        return func
    return decorator
