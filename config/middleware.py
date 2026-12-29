import logging
from ipaddress import ip_address

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils.cache import add_never_cache_headers

error_logger = logging.getLogger("app.errors")


def client_ip(request):
    """Accept a single normalized address only from a configured direct proxy."""
    peer = request.META.get("REMOTE_ADDR", "-")
    if peer in settings.TRUSTED_PROXY_IPS:
        try:
            return str(ip_address(request.META.get("HTTP_X_REAL_IP", "")))
        except ValueError:
            pass
    return peer


def _user_label(request):
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        return str(user.pk)
    return "anonymous"


class PrivateResponseMiddleware:
    """Keep account, cart and invoice responses out of browser and shared caches."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated:
            add_never_cache_headers(response)
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response


class UserErrorLoggingMiddleware:
    """Record unhandled exceptions, HTTP 4xx/5xx responses, and user error alerts."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        user_label = _user_label(request)
        ip_addr = client_ip(request)
        path = request.get_full_path().partition("?")[0]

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
                    " ".join(str(msg.message).splitlines())[:250],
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
            request.get_full_path().partition("?")[0],
            _user_label(request),
            client_ip(request),
            exception,
        )
        return None
