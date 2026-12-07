"""Server errors by e-mail (security #10), in place of Django's own error e-mails, whose full reports carry the
request's headers, cookies and body: here only the method, the path, the account's id and the traceback.

A logging handler on the `django` logger (settings.LOGGING): a 500 (`django.request`) or a suspicious request
(`django.security`). Through `audit.alerts.alert`, so each kind of error (its exception and where it was raised)
e-mails at most once an hour.
"""
import logging
import traceback

from django.utils import timezone


class ErrorEmailHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            from audit.alerts import alert  # not at import: logging is set up before the apps are loaded

            exc = record.exc_info[1] if record.exc_info else None
            frames = traceback.extract_tb(record.exc_info[2]) if record.exc_info and record.exc_info[2] else []
            where = f"{frames[-1].filename}:{frames[-1].lineno}" if frames else record.getMessage()[:120]
            what = type(exc).__name__ if exc else record.name
            request = getattr(record, "request", None)
            lines = [f"{record.getMessage()}", f"At: {timezone.now():%Y-%m-%d %H:%M:%S} UTC"]
            if request is not None:
                user = getattr(request, "user", None)
                lines += [f"Request: {request.method} {request.path}",
                          f"Account id: {user.pk if user is not None and user.is_authenticated else '-'}"]
            if record.exc_info:
                lines += ["", "".join(traceback.format_exception(*record.exc_info))]
            alert(f"error:{what}:{where}", f"Error: {what}" + (f": {str(exc)[:80]}" if exc else ""),
                  "\n".join(lines))
        except Exception:
            self.handleError(record)
