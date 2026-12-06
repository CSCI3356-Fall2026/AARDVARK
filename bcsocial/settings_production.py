"""Fail-closed production configuration. See DEPLOYMENT.md."""
import os
from urllib.parse import urlsplit
import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from .settings import *  # noqa: F403


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"Required production variable missing: {name}")
    return value


def csv(name):
    return [value.strip() for value in os.environ.get(name, "").split(",") if value.strip()]


DEBUG = False
LOCAL_TEST_LOGIN_ENABLED = False
SECRET_KEY = required("SECRET_KEY")
if len(SECRET_KEY) < 50 or SECRET_KEY == "local-development-only-bcsocial-prototype":
    raise ImproperlyConfigured("Use a new production SECRET_KEY of at least 50 characters.")
ALLOWED_HOSTS = csv("ALLOWED_HOSTS")
render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if render_host and render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(render_host)
if not ALLOWED_HOSTS or any(host == "*" or "/" in host or ":" in host for host in ALLOWED_HOSTS):
    raise ImproperlyConfigured("ALLOWED_HOSTS must list exact production hostnames.")
CSRF_TRUSTED_ORIGINS = csv("CSRF_TRUSTED_ORIGINS")
if render_host and f"https://{render_host}" not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(f"https://{render_host}")
if not CSRF_TRUSTED_ORIGINS or any(urlsplit(origin).scheme != "https" or not urlsplit(origin).hostname or "*" in origin for origin in CSRF_TRUSTED_ORIGINS):
    raise ImproperlyConfigured("CSRF_TRUSTED_ORIGINS must list exact HTTPS origins.")
STATIC_ROOT = Path(os.environ.get("STATIC_ROOT", str(BASE_DIR / "staticfiles")))
DATABASES = {"default": dj_database_url.parse(required("DATABASE_URL"), conn_max_age=60, conn_health_checks=True)}
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("Production requires PostgreSQL.")
# Render internal database traffic stays on its private network. Use require for external DB URLs.
DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = os.environ.get("DATABASE_SSLMODE", "require")
MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1, "whitenoise.middleware.WhiteNoiseMiddleware")
STORAGES = {
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": required("AWS_STORAGE_BUCKET_NAME"),
            "access_key": required("AWS_ACCESS_KEY_ID"),
            "secret_key": required("AWS_SECRET_ACCESS_KEY"),
            "endpoint_url": required("AWS_S3_ENDPOINT_URL"),
            "region_name": os.environ.get("AWS_S3_REGION_NAME", "auto"),
            "signature_version": "s3v4", "default_acl": None,
            "querystring_auth": True, "querystring_expire": 3600,
            "file_overwrite": False, "location": "media",
            "object_parameters": {"CacheControl": "private, max-age=300"},
        },
    },
}
if urlsplit(STORAGES["default"]["OPTIONS"]["endpoint_url"]).scheme != "https":
    raise ImproperlyConfigured("Object storage endpoint must use HTTPS.")
AUTHENTICATION_BACKENDS = ["bcsocial.auth.GoogleSessionBackend"]
SOCIALACCOUNT_ONLY = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = False
ALLOWED_EMAIL_DOMAIN = "bc.edu"
SOCIALACCOUNT_PROVIDERS = {"google": {
    "APPS": [{"client_id": required("GOOGLE_CLIENT_ID"), "secret": required("GOOGLE_CLIENT_SECRET")}],
    "SCOPE": ["profile", "email"],
    "AUTH_PARAMS": {"hd": "bc.edu", "prompt": "select_account"},
}}
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "3600"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Keep best-effort page-triggered refresh out of production workers; use fetch_news explicitly.
NEWS_AUTO_REFRESH = False
LOGGING = {"version": 1, "disable_existing_loggers": False,
           "handlers": {"console": {"class": "logging.StreamHandler"}},
           "root": {"handlers": ["console"], "level": "INFO"}}
# Deliberate: do not impose HSTS on unrelated subdomains or preload a team domain.
# All other deployment security checks remain enabled.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
