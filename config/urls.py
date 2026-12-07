import re

from django.conf import settings
from django.conf.urls.static import static
from django.http import HttpResponse
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve

FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect width='64' height='64' rx='14' fill='#2563eb'/>"
    "<text x='50%' y='54%' text-anchor='middle' dominant-baseline='middle' "
    "font-family='Arial,sans-serif' font-size='28' font-weight='800' fill='white'>AS</text>"
    "</svg>"
)


def favicon_view(_request):
    return HttpResponse(FAVICON_SVG, content_type="image/svg+xml")


urlpatterns = [
    path("favicon.ico", favicon_view, name="favicon"),
    path("", include("store.urls")),
    path("", include("accounts.urls")),
    path("panel/", include("panel.urls")),
    re_path(
        r"^admin(?:/.*)?$",
        RedirectView.as_view(pattern_name="panel:dashboard", permanent=False),
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif getattr(settings, "SERVE_MEDIA", False):
    media_prefix = re.escape(settings.MEDIA_URL.lstrip("/"))
    urlpatterns += [
        re_path(
            rf"^{media_prefix}(?P<path>.*)$",
            serve,
            {"document_root": settings.MEDIA_ROOT},
        ),
    ]
