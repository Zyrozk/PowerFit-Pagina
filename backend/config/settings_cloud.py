from .settings import *
from datetime import timedelta

DEBUG = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "safe_internal": {
            "()": "config.logging.SafeExceptionFormatter",
            "format": "%(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "cloud_stderr": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stderr",
            "formatter": "safe_internal",
            "level": "ERROR",
        },
    },
    "loggers": {
        "django.request": {
            "handlers": ["cloud_stderr"],
            "level": "ERROR",
            "propagate": False,
        },
        "django.db.backends.base": {
            "handlers": ["cloud_stderr"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}

ENROLAMIENTO_PRUEBA_VIDA_OBLIGATORIA = (
    os.environ.get(
        "ENROLAMIENTO_PRUEBA_VIDA_OBLIGATORIA",
        "false",
    )
    .strip()
    .lower()
    in {"1", "true", "yes", "on"}
)

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

POWERFIT_FERNET_KEY = os.environ["POWERFIT_FERNET_KEY"]

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ["DJANGO_ALLOWED_HOSTS"].split(",")
    if host.strip()
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["DB_NAME"],
        "USER": os.environ["DB_USER"],
        "PASSWORD": os.environ["DB_PASSWORD"],
        "HOST": os.environ["DB_HOST"],
        "PORT": "5432",
        "CONN_MAX_AGE": 0,
        "OPTIONS": {
            "connect_timeout": 15,
        },
    }
}

MIDDLEWARE = list(MIDDLEWARE)

MIDDLEWARE.insert(
    MIDDLEWARE.index(
        "django.middleware.security.SecurityMiddleware"
    ) + 1,
    "whitenoise.middleware.WhiteNoiseMiddleware"
)

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

GS_BUCKET_NAME = os.environ["GS_BUCKET_NAME"]
GS_DEFAULT_ACL = None
GS_QUERYSTRING_AUTH = True
GS_EXPIRATION = timedelta(minutes=15)
GS_IAM_SIGN_BLOB = True
GS_SA_EMAIL = "powerfit-backend@powerfit-copiapo.iam.gserviceaccount.com"

STORAGES = {
    "default": {
        "BACKEND": "storages.backends.gcloud.GoogleCloudStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

SECURE_PROXY_SSL_HEADER = (
    "HTTP_X_FORWARDED_PROTO",
    "https",
)

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        ""
    ).split(",")
    if origin.strip()
]

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CSRF_TRUSTED_ORIGINS",
        ""
    ).split(",")
    if origin.strip()
]