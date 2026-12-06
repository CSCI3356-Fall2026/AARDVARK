"""Asset collection only; never use this settings module to serve requests."""
from .settings import *  # noqa: F403

DEBUG = False
LOCAL_TEST_LOGIN_ENABLED = False
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
