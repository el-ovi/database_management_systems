"""Загрузка и хранение картинок учреждений и комнат.

Файлы лежат в static/uploads под случайными именами, в БД хранится только имя.
"""
import base64
import binascii
import os
import re
import secrets

import config
from router import ApiError

NAME_RE = re.compile(r"[0-9a-f]{32}\.(jpg|png|webp)")


def _matches_format(raw, ext):
    """Проверка по первым байтам файла: тип из заголовка запроса легко подделать."""
    if ext == ".jpg":
        return raw[:3] == b"\xff\xd8\xff"
    if ext == ".png":
        return raw[:8] == b"\x89PNG\r\n\x1a\n"
    if ext == ".webp":
        return raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


def save_data_url(data):
    """Принимает картинку в виде data:image/png;base64,... и возвращает имя файла."""
    if not isinstance(data, str) or not data.startswith("data:"):
        raise ApiError(400, "Не удалось прочитать изображение")
    header, _, encoded = data.partition(",")
    mime = header[5:].split(";")[0].lower()
    ext = config.ALLOWED_IMAGE_TYPES.get(mime)
    if ext is None:
        raise ApiError(400, "Допустимы изображения JPG, PNG и WEBP")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "Не удалось прочитать изображение")
    if len(raw) > config.MAX_IMAGE_BYTES:
        limit_mb = config.MAX_IMAGE_BYTES // (1024 * 1024)
        raise ApiError(413, f"Изображение больше {limit_mb} МБ")
    if not _matches_format(raw, ext):
        raise ApiError(400, "Файл не является изображением выбранного формата")

    os.makedirs(config.UPLOAD_DIR, exist_ok=True)
    name = secrets.token_hex(16) + ext
    with open(os.path.join(config.UPLOAD_DIR, name), "wb") as f:
        f.write(raw)
    return name


def check_name(name):
    """Проверяет имя файла, пришедшее от клиента. Пустое значение даёт None."""
    if not name:
        return None
    if not isinstance(name, str) or not NAME_RE.fullmatch(name) \
            or not os.path.isfile(os.path.join(config.UPLOAD_DIR, name)):
        raise ApiError(400, "Изображение не найдено, загрузите его заново")
    return name


def delete(name):
    """Удаляет файл, если имя корректно. Ошибки удаления не критичны."""
    if name and NAME_RE.fullmatch(name):
        try:
            os.remove(os.path.join(config.UPLOAD_DIR, name))
        except OSError:
            pass
