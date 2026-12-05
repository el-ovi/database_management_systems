"""Отчёты бухгалтера (страница 2.5). Формируются по запросу и отдаются файлом .xlsx."""
import io
from datetime import datetime, timedelta
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

import access
import db
from router import ApiError, FileResponse, route

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_PERIOD_DAYS = 3660
DATE_FORMAT = "DD.MM.YYYY HH:MM:SS"
MONEY_FORMAT = "#,##0.00"
DURATION_FORMAT = "[h]:mm:ss"
HOURS_FORMAT = "0.00##"
NO_ACCOUNT = "(без учётной записи)"


def _period(req):
    """Границы отчётного периода: [from, to + 1 минута). Конец включает всю выбранную минуту."""
    def parse(name, label):
        raw = req.arg(name)
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            raise ApiError(400, f"{label}: некорректная дата и время")
    start = parse("from", "Начало периода")
    end = parse("to", "Конец периода")
    if end < start:
        raise ApiError(400, "Конец периода раньше его начала")
    if end - start > timedelta(days=MAX_PERIOD_DAYS):
        raise ApiError(400, "Период не должен быть длиннее 10 лет")
    return start, end, end + timedelta(minutes=1)


def _file_name(prefix, start, end):
    return f"{prefix}_{start:%Y%m%d-%H%M}_{end:%Y%m%d-%H%M}.xlsx"


def _header(sheet, titles):
    sheet.append(titles)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")


def _widths(sheet, widths):
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width


def _to_file(workbook, name):
    buffer = io.BytesIO()
    workbook.save(buffer)
    return FileResponse(name, XLSX_TYPE, buffer.getvalue())


def _duration(row):
    """Полное время брони: конец минус начало."""
    return row["end_time"] - row["start_time"]


@route("GET", "/api/report/bookings", auth=True)
def bookings_report(req):
    """Оплаченные брони учреждения за период в двух таблицах (листах файла)."""
    inst_id = req.int_arg("institution_id")
    access.require_role(req, inst_id, access.ACCOUNTANT)
    start, end, end_exclusive = _period(req)

    rows = db.fetch_all(
        """
        SELECT r.room_id, r.number, b.paid_at, b.start_time, b.end_time, b.total_price, c.login
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
          LEFT JOIN client c ON c.client_id = b.client_id
         WHERE r.institution_id = %s
           AND b.status IN ('в процессе', 'завершена')
           AND b.paid_at >= %s AND b.paid_at < %s
         ORDER BY r.number, r.room_id, b.paid_at, b.booking_id
        """,
        (inst_id, start, end_exclusive))

    workbook = Workbook()

    # Лист 1: пять столбцов. Стоимость брони - это цена, записанная при бронировании:
    # время брони, умноженное на цену выбранного тарифа этой комнаты (тариф потом могут изменить,
    # поэтому пересчитывать из текущих тарифов нельзя).
    detail = workbook.active
    detail.title = "Брони"
    _header(detail, ["ID комнаты", "Номер комнаты", "Дата и время оплаты",
                     "Полное время бронирования", "Стоимость брони, руб."])
    for row in rows:
        detail.append([row["room_id"], row["number"], row["paid_at"], _duration(row), float(row["total_price"])])
        line = detail.max_row
        detail.cell(row=line, column=3).number_format = DATE_FORMAT
        detail.cell(row=line, column=4).number_format = DURATION_FORMAT
        detail.cell(row=line, column=5).number_format = MONEY_FORMAT
    _widths(detail, [14, 16, 24, 28, 22])

    # Лист 2: по строке на бронь; время - число часов (дробное)
    hours = workbook.create_sheet("Количество броней")
    _header(hours, ["ID комнаты", "Номер комнаты", "Логин клиента", "Время бронирования, ч"])
    for row in rows:
        hours.append([row["room_id"], row["number"], row["login"] or NO_ACCOUNT,
                      _duration(row).total_seconds() / 3600])
        hours.cell(row=hours.max_row, column=4).number_format = HOURS_FORMAT
    _widths(hours, [14, 16, 24, 24])

    return _to_file(workbook, _file_name("bookings", start, end))


@route("GET", "/api/report/income", auth=True)
def income_report(req):
    """Доход за период: оплаченные брони («в процессе» и «завершена») и итоговая сумма."""
    inst_id = req.int_arg("institution_id")
    access.require_role(req, inst_id, access.ACCOUNTANT)
    start, end, end_exclusive = _period(req)

    rows = db.fetch_all(
        """
        SELECT r.room_id, b.paid_at, b.total_price
          FROM booking b
          JOIN room r ON r.room_id = b.room_id
         WHERE r.institution_id = %s
           AND b.status IN ('в процессе', 'завершена')
           AND b.paid_at >= %s AND b.paid_at < %s
         ORDER BY b.paid_at, b.booking_id
        """,
        (inst_id, start, end_exclusive))

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Доход"
    _header(sheet, ["ID комнаты", "Дата и время оплаты", "Стоимость, руб."])

    total = Decimal("0")          # счётчик отдельный для каждого отчёта
    for row in rows:
        sheet.append([row["room_id"], row["paid_at"], float(row["total_price"])])
        sheet.cell(row=sheet.max_row, column=2).number_format = DATE_FORMAT
        sheet.cell(row=sheet.max_row, column=3).number_format = MONEY_FORMAT
        total += row["total_price"]

    # Две пустые строки, затем общий доход за период
    sheet.append([])
    sheet.append([])
    sheet.append(["Общий доход за период", None, float(total)])
    last = sheet.max_row
    sheet.cell(row=last, column=1).font = Font(bold=True)
    sheet.cell(row=last, column=3).font = Font(bold=True)
    sheet.cell(row=last, column=3).number_format = MONEY_FORMAT
    _widths(sheet, [24, 24, 18])

    return _to_file(workbook, _file_name("income", start, end))
