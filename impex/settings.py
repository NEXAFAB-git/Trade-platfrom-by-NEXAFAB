from __future__ import annotations

import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("IMPEX_DEBUG", "false").lower() == "true"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY and not DEBUG:
    raise RuntimeError("DJANGO_SECRET_KEY is required outside development.")
if not SECRET_KEY:
    SECRET_KEY = "local-development-only-change-me"

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is required.")
DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=60)}

ALLOWED_HOSTS = [h.strip() for h in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [u.strip() for u in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if u.strip()]

INSTALLED_APPS = ["django.contrib.contenttypes", "identity"]
MIDDLEWARE = [
    "impex.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
ROOT_URLCONF = "impex.urls"
TEMPLATES = []
WSGI_APPLICATION = "impex.wsgi.application"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en-us"
APPEND_SLASH = False

SESSION_COOKIE_NAME = "impex_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = os.getenv("IMPEX_COOKIE_SECURE", "true" if not DEBUG else "false").lower() == "true"
CSRF_COOKIE_NAME = "impex_csrf"
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

DEFAULT_FROM_EMAIL = os.getenv("IMPEX_FROM_EMAIL", "IMPEX <no-reply@example.invalid>")
EMAIL_BACKEND = os.getenv("DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend" if DEBUG else "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").lower() == "true"
EMAIL_TIMEOUT = 10
IMPEX_PUBLIC_BASE_URL = os.getenv("IMPEX_PUBLIC_BASE_URL", "http://localhost:3000").rstrip("/")
IMPEX_EMAIL_ENCRYPTION_KEY = os.getenv("IMPEX_EMAIL_ENCRYPTION_KEY", "")
if not DEBUG:
    if EMAIL_BACKEND == "django.core.mail.backends.console.EmailBackend":
        raise RuntimeError("Console email backend is forbidden outside development.")
    if not os.getenv("EMAIL_HOST") or not os.getenv("IMPEX_FROM_EMAIL"):
        raise RuntimeError("EMAIL_HOST and IMPEX_FROM_EMAIL are required outside development.")
    if not IMPEX_EMAIL_ENCRYPTION_KEY:
        raise RuntimeError("IMPEX_EMAIL_ENCRYPTION_KEY is required outside development.")
    if not IMPEX_PUBLIC_BASE_URL.startswith("https://"):
        raise RuntimeError("IMPEX_PUBLIC_BASE_URL must use HTTPS outside development.")
BUSINESS_INVITATION_TTL_SECONDS = int(os.getenv("BUSINESS_INVITATION_TTL_SECONDS", str(7 * 24 * 60 * 60)))
AUTH_SESSION_TTL_SECONDS = int(os.getenv("AUTH_SESSION_TTL_SECONDS", str(14 * 24 * 60 * 60)))
AUTH_TOKEN_TTL_SECONDS = int(os.getenv("AUTH_TOKEN_TTL_SECONDS", str(30 * 60)))
EMAIL_VERIFICATION_TTL_SECONDS = int(os.getenv("EMAIL_VERIFICATION_TTL_SECONDS", str(24 * 60 * 60)))
PASSWORD_RESET_TTL_SECONDS = int(os.getenv("PASSWORD_RESET_TTL_SECONDS", str(30 * 60)))


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "impex.logging.JsonLogFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.getenv("IMPEX_LOG_LEVEL", "INFO").upper(),
    },
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "identity": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "impex": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
