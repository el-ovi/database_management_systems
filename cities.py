"""Поиск похожих названий городов, чтобы «москва», «Москва» и «Масква» не стали тремя разными городами."""
import re
from difflib import SequenceMatcher

SIMILAR_RATIO = 0.8


def normalize(name):
    """Сравнимый вид названия: без регистра, ё = е, дефисы и пробелы равнозначны."""
    text = str(name or "").casefold().replace("ё", "е")
    return re.sub(r"[\s\-\u2010-\u2015_.,]+", " ", text).strip()


def find_match(typed, existing):
    """Ищет в списке существующих городов тот, что совпадает с введённым.

    existing - названия в порядке убывания популярности.
    Возвращает ("same", город), если отличается только запись (регистр, ё, дефис),
    ("similar", город), если названия лишь похожи (опечатка), иначе (None, None).
    Точное совпадение вернётся как ("same", тот же город): подсказка не нужна.
    """
    target = normalize(typed)
    if not target:
        return None, None
    for city in existing:
        if city == typed:
            return "same", city
    for city in existing:
        if normalize(city) == target:
            return "same", city
    best, best_ratio = None, 0.0
    for city in existing:
        ratio = SequenceMatcher(None, target, normalize(city)).ratio()
        if ratio > best_ratio:
            best, best_ratio = city, ratio
    if best is not None and best_ratio >= SIMILAR_RATIO:
        return "similar", best
    return None, None
