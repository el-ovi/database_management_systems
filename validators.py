import re
from datetime import date, time

import config
from router import ApiError

_PHONE_JUNK = re.compile(r"[\s\-()]")
_PHONE_FINAL = re.compile(r"\+\d{11,15}")
_HHMM = re.compile(r"(\d{1,2}):(\d{2})")


def normalize_phone(raw):
    """Приводит телефон к виду +79991234567 или возвращает None.

    Номера 8XXXXXXXXXX и 7XXXXXXXXXX превращаются в +7XXXXXXXXXX,
    чтобы один и тот же номер не попал в базу в двух записях.
    """
    phone = _PHONE_JUNK.sub("", str(raw or "").strip())
    if not phone:
        return None
    if phone.startswith("+"):
        pass
    elif phone.startswith("8") and len(phone) == 11:
        phone = "+7" + phone[1:]
    else:
        phone = "+" + phone
    return phone if _PHONE_FINAL.fullmatch(phone) else None


def normalize_phone_prefix(raw):
    """Начало номера для поиска: те же правила, что у normalize_phone, но номер может быть неполным.

    «+7900», «7900» и «8900» дают «+7900», «+7900» и «+7900»: плюс в начале дописывается сам,
    а ведущая восьмёрка заменяется на +7. Возвращает None, если ввода нет или в нём есть не только цифры.
    """
    text = _PHONE_JUNK.sub("", str(raw or "").strip())
    if text.startswith("+"):
        text = text[1:]
    elif text.startswith("8"):
        text = "7" + text[1:]
    if not text or not text.isascii() or not text.isdigit() or len(text) > 15:
        return None
    return "+" + text


def require_phone(raw, field_name="Телефон"):
    phone = normalize_phone(raw)
    if phone is None:
        raise ApiError(400, f"{field_name}: введите номер в формате +79991234567")
    return phone


def looks_like_phone(text):
    """True, если строка состоит только из символов, возможных в телефоне."""
    return bool(re.fullmatch(r"[+\d\s\-()]+", text or ""))


def parse_date(raw):
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        raise ApiError(400, "Некорректная дата")


def parse_hhmm(raw, field_name="Время"):
    match = _HHMM.fullmatch(str(raw or "").strip())
    if not match:
        raise ApiError(400, f"{field_name}: ожидается формат ЧЧ:ММ")
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        raise ApiError(400, f"{field_name}: такого времени не бывает")
    return time(hours, minutes)


def clean_text(raw, max_len, field_name):
    """Строка без пробелов по краям; пустая строка превращается в None."""
    text = str(raw or "").strip()
    if len(text) > max_len:
        raise ApiError(400, f"{field_name}: не больше {max_len} символов")
    return text or None


def require_text(raw, max_len, field_name):
    """Обязательное текстовое поле."""
    text = clean_text(raw, max_len, field_name)
    if text is None:
        raise ApiError(400, f"{field_name}: обязательное поле")
    return text


# Часть до @: латинские буквы, цифры и . _ % + -; точки не в начале, не в конце и не подряд
_EMAIL_LOCAL = re.compile(r"[A-Za-z0-9_%+\-]+(?:\.[A-Za-z0-9_%+\-]+)*")
# Часть домена между точками: буквы и цифры, дефисы только внутри
_EMAIL_LABEL = re.compile(r"[^\W_]+(?:-+[^\W_]+)*")


def check_email(raw):
    """Проверка адреса почты. Возвращает адрес с доменом в нижнем регистре.

    Адрес должен содержать ровно один символ @, корректные части до и после него,
    а домен верхнего уровня (после последней точки) входить в config.EMAIL_DOMAINS.
    """
    email = str(raw or "").strip()
    if "@" not in email:
        raise ApiError(400, "Почта: адрес должен содержать символ @")
    if email.count("@") != 1:
        raise ApiError(400, "Почта: символ @ должен быть только один")
    local, domain = email.split("@")
    if not local or len(local) > 64 or not _EMAIL_LOCAL.fullmatch(local):
        raise ApiError(400, "Почта: до символа @ допустимы латинские буквы, цифры и знаки . _ % + -")
    labels = domain.lower().split(".")
    if len(labels) < 2 or any(not (0 < len(x) <= 63 and _EMAIL_LABEL.fullmatch(x)) for x in labels):
        raise ApiError(400, "Почта: после @ ожидается домен вида example.ru")
    zone = labels[-1]
    allowed = {x.lower() for x in config.EMAIL_DOMAINS}
    if zone not in allowed:
        sample = ", ".join(config.EMAIL_DOMAINS[:12])
        raise ApiError(400, f"Почта: домен «.{zone}» не входит в список допустимых ({sample} и другие)")
    if len(email) > 254:
        raise ApiError(400, "Почта слишком длинная")
    return local + "@" + domain.lower()


# Слово ФИО: только буквы; дефис и апостроф допускаются внутри (Иванов-Петров, О'Нил)
_NAME_WORD = re.compile(r"[^\W\d_]+(?:[-'\u2019][^\W\d_]+)*")


def check_full_name(raw, required=False):
    """ФИО: две части («Фамилия Имя») или три («Фамилия Имя Отчество»).

    Части разделены ровно одним пробелом, цифр и других знаков нет.
    Пустая строка допустима, если required=False (тогда возвращается None).
    """
    text = str(raw or "").strip()
    if not text:
        if required:
            raise ApiError(400, "ФИО: обязательное поле")
        return None
    if len(text) > 150:
        raise ApiError(400, "ФИО: не больше 150 символов")
    if any(ch.isdigit() for ch in text):
        raise ApiError(400, "ФИО не должно содержать цифр")
    words = text.split(" ")
    if len(words) not in (2, 3) or any(word == "" for word in words):
        raise ApiError(400, "ФИО: введите Фамилию и Имя или Фамилию, Имя и Отчество, "
                            "каждое слово отдельно, через один пробел")
    if not all(_NAME_WORD.fullmatch(word) for word in words):
        raise ApiError(400, "ФИО может содержать только буквы (внутри слова допустим дефис)")
    if any(len(word) > 60 for word in words):
        raise ApiError(400, "ФИО: каждое слово не длиннее 60 символов")
    return text


def split_full_name(text):
    """Раскладывает проверенное ФИО на (фамилия, имя, отчество). Пустое имя даёт три None."""
    if not text:
        return None, None, None
    words = text.split(" ")
    return words[0], words[1], (words[2] if len(words) > 2 else None)
