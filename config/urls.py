from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),  # language switcher (set_language)
    path("accounts/", include("accounts.urls")),
    path("rooms/", include("rooms.urls")),
    path("reservations/", include("reservations.urls")),
    path("guests/", include("guests.urls")),
    path("housekeeping/", include("housekeeping.urls")),
    path("events/", include("events.urls")),
    path("", include("dashboard.urls")),
]

# Serve user-uploaded media (room type photos) during development only.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
