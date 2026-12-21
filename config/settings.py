import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY", "dev-only-change-this-secret-must-never-be-used-outside-local-testing"
)
DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = [host.strip() for host in os.getenv(
    "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1"
).split(",") if host.strip()]
DB_ENGINE = os.getenv("DB_ENGINE", "django.db.backends.postgresql")
DB_PASSWORD = os.getenv("DB_PASSWORD", "change-me")
REDIS_URL = os.getenv("REDIS_URL", "")

if not DEBUG:
    if SECRET_KEY.startswith("dev-only-") or len(SECRET_KEY) < 50:
        raise ImproperlyConfigured("Set a strong DJANGO_SECRET_KEY outside development.")
    if DB_ENGINE != "django.db.backends.postgresql" or DB_PASSWORD in ("", "change-me"):
        raise ImproperlyConfigured("Configure PostgreSQL and a non-default DB_PASSWORD in production.")
    if not REDIS_URL:
        raise ImproperlyConfigured("Configure REDIS_URL for shared production cache and throttling.")
    if not os.getenv("DJANGO_ALLOWED_HOSTS") or "*" in ALLOWED_HOSTS:
        raise ImproperlyConfigured("Configure explicit DJANGO_ALLOWED_HOSTS in production.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "accounts.apps.AccountsConfig",
    "profiles.apps.ProfilesConfig",
    "connections.apps.ConnectionsConfig",
    "safety.apps.SafetyConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "common.middleware.RequestIdMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {
        "context_processors": [
            "django.template.context_processors.debug",
            "django.template.context_processors.request",
            "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages",
        ],
    },
}]
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": DB_ENGINE,
        "NAME": os.getenv("DB_NAME", "ashang"),
        "USER": os.getenv("DB_USER", "ashang"),
        "PASSWORD": DB_PASSWORD,
        "HOST": os.getenv("DB_HOST", "127.0.0.1"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }
}

CACHES = {
    "default": {
        "BACKEND": (
            "django.core.cache.backends.redis.RedisCache"
            if REDIS_URL
            else "django.core.cache.backends.locmem.LocMemCache"
        ),
        "LOCATION": REDIS_URL or "ashang-local",
        "KEY_PREFIX": "ashang",
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "common.throttles.NetworkRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": os.getenv("RATE_LIMIT_ANON", "20/min"),
        "user": os.getenv("RATE_LIMIT_USER", "120/min"),
        "discovery": os.getenv("RATE_LIMIT_DISCOVERY", "20/min"),
        "messages": os.getenv("RATE_LIMIT_MESSAGES", "30/min"),
        "exports": os.getenv("RATE_LIMIT_EXPORTS", "3/hour"),
        "connection_requests": os.getenv("RATE_LIMIT_CONNECTION_REQUESTS", "20/hour"),
        "safety_reports": os.getenv("RATE_LIMIT_SAFETY_REPORTS", "5/hour"),
        "blocks": os.getenv("RATE_LIMIT_BLOCKS", "20/hour"),
        "network": os.getenv("RATE_LIMIT_NETWORK", "300/min"),
    },
    "EXCEPTION_HANDLER": "common.api.exception_handler",
    "DEFAULT_PAGINATION_CLASS": "common.pagination.ApiCursorPagination",
    "PAGE_SIZE": 20,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=10),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

DISCOVERY_MIN_COHORT = max(5, int(os.getenv("DISCOVERY_MIN_COHORT", "5")))
DISCOVERY_PAGE_SIZE = min(50, max(1, int(os.getenv("DISCOVERY_PAGE_SIZE", "20"))))
DISCOVERY_CANDIDATE_TTL_SECONDS = max(
    60, int(os.getenv("DISCOVERY_CANDIDATE_TTL_SECONDS", "600"))
)
TERMS_VERSION = os.getenv("TERMS_VERSION", "1")

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    if os.getenv("DJANGO_TRUSTED_PROXY_TLS", "false").lower() == "true":
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
