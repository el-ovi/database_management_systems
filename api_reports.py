from router import route
from services import report_service


@route("GET", "/api/report/bookings", auth=True)
def bookings_report(req):
    return report_service.build_bookings_report(
        req,
        req.int_arg("institution_id"),
        req.arg("from"),
        req.arg("to"),
    )


@route("GET", "/api/report/income", auth=True)
def income_report(req):
    return report_service.build_income_report(
        req,
        req.int_arg("institution_id"),
        req.arg("from"),
        req.arg("to"),
    )
