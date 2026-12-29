from datetime import timedelta

from django.db.models import F
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from config.middleware import client_ip

from .models import AuthWindow

WINDOW = timedelta(minutes=15)


def reserve_attempt(scope, limit):
    """Count before expensive work. A conditional update enforces the cap across workers."""
    now = timezone.now()
    key = salted_hmac("accounts.throttle", scope, algorithm="sha256").hexdigest()
    counter, created = AuthWindow.objects.get_or_create(key=key, defaults={"expires_at": now + WINDOW})
    if created:
        AuthWindow.objects.filter(expires_at__lte=now).delete()
    elif counter.expires_at <= now:
        AuthWindow.objects.filter(pk=key, expires_at__lte=now).update(
            attempts=0, expires_at=now + WINDOW
        )
    return AuthWindow.objects.filter(pk=key, attempts__lt=limit).update(attempts=F("attempts") + 1)


@method_decorator([never_cache, sensitive_post_parameters()], name="dispatch")
class AuthThrottleMixin:
    """Use the connection address, never arbitrary forwarding headers."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if request.user.is_staff:
                return redirect("panel:dashboard")
            return redirect("store:home")
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        address = client_ip(request)
        if self.auth_action == "login":
            email = request.POST.get("username", "").strip().lower()[:255]
            allowed = reserve_attempt(f"login:{address}", 50) and reserve_attempt(
                f"login:{address}:{email}", 10
            )
        else:
            allowed = reserve_attempt(f"register:{address}", 10)
        if not allowed:
            response = render(request, "429.html", status=429)
            response["Retry-After"] = str(int(WINDOW.total_seconds()))
            return response
        return super().post(request, *args, **kwargs)
