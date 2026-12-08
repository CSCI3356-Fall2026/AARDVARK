from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from django.contrib import admin
from .health import health
from mediafiles.views import image as database_image

urlpatterns = [
    path("uploads/<str:token>/", database_image, name="database_media"),
    path("notifications/", include("notifications.urls")),
    path("healthz/", health, name="health"),
    path("accounts/", include("allauth.urls")),
    path("admin/", admin.site.urls),
    path("marketplace/", include("marketplace.urls")),
    path("connections/", include("connections.urls")),
    path("hunt/", include("geocache.urls")),
    path("", include("frontend.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if settings.DEBUG and getattr(settings, "LOCAL_TEST_LOGIN_ENABLED", False):
    from accounts.dev_login import local_login
    urlpatterns += [path("dev/login/", local_login, name="local_test_login")]
