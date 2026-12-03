from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path, re_path
from django.views.generic import RedirectView

urlpatterns = [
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
