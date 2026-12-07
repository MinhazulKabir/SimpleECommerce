import logging

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404

error_logger = logging.getLogger("app.errors")


def _client_ip(request):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "-")


def _user_label(request):
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        email = getattr(user, "email", "") or str(user.pk)
        return f"{email} (id={user.pk})"
    return "anonymous"


class UserErrorLoggingMiddleware:
    """Record unhandled exceptions, HTTP 4xx/5xx responses, and user error alerts."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        user_label = _user_label(request)
        ip_addr = _client_ip(request)
        path = request.get_full_path()

        # Peek newly queued error messages without consuming them from session/cookies.
        storage = getattr(request, "_messages", None)
        queued = getattr(storage, "_queued_messages", None) or ()
        for msg in queued:
            if msg.level >= messages.ERROR:
                error_logger.warning(
                    "User error message | %s %s | user=%s | ip=%s | message=%s",
                    request.method,
                    path,
                    user_label,
                    ip_addr,
                    msg.message,
                )

        if response.status_code >= 500:
            if not getattr(request, "_error_already_logged", False):
                error_logger.error(
                    "HTTP %s | %s %s | user=%s | ip=%s",
                    response.status_code,
                    request.method,
                    path,
                    user_label,
                    ip_addr,
                )
        elif response.status_code >= 400:
            error_logger.warning(
                "HTTP %s | %s %s | user=%s | ip=%s",
                response.status_code,
                request.method,
                path,
                user_label,
                ip_addr,
            )

        return response

    def process_exception(self, request, exception):
        if isinstance(exception, (Http404, PermissionDenied)):
            return None
        request._error_already_logged = True
        error_logger.exception(
            "Unhandled %s | %s %s | user=%s | ip=%s | detail=%s",
            type(exception).__name__,
            request.method,
            request.get_full_path(),
            _user_label(request),
            _client_ip(request),
            exception,
        )
        return None
