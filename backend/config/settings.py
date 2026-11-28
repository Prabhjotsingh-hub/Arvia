import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent


def env(key, default=None, cast=str):
    value = os.environ.get(key, default)
    if value is None:
        return None
    if cast is bool:
        return str(value).lower() in {"1", "true", "yes", "on"}
    if cast is list:
        return [item.strip() for item in str(value).split(",") if item.strip()]
    return cast(value)


SECRET_KEY = env("DJANGO_SECRET_KEY", "insecure-development-key")
DEBUG = env("DJANGO_DEBUG", "1", bool)
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS", "*", list)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "corsheaders",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.audit",
    "apps.marketdata",
    "apps.sentiment",
    "apps.forecasting",
    "apps.correlation",
    "apps.fusion",
    "apps.pipeline",
    "apps.backtesting",
    "apps.assistant",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.core.middleware.RequestContextMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

DATABASES = {
    "default": dj_database_url.parse(
        env("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}"), conn_max_age=60
    )
}

if env("REDIS_URL"):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": env("REDIS_URL"),
        }
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173", list)
CORS_EXPOSE_HEADERS = ["X-Request-ID", "X-Response-Time-ms"]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.ApiKeyAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "apps.core.throttles.OrgRateThrottle",
        "rest_framework.throttling.AnonRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "org": "600/min",
        "anon": "30/min",
        "onboard": "5/hour",
        "assistant": "30/min",
        "heavy": "20/hour",
    },
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.exceptions.exception_handler",
    "DEFAULT_VERSIONING_CLASS": None,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "UPDATE_LAST_LOGIN": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "ARVIA Research and Decision-Support API",
    "DESCRIPTION": "B2B financial research platform. Outputs are research briefs, not investment advice.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

CELERY_BROKER_URL = env("CELERY_BROKER_URL", "redis://localhost:6379/1")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", "redis://localhost:6379/2")
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_SOFT_TIME_LIMIT = 900
CELERY_TASK_TIME_LIMIT = 1200
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {
    "apps.backtesting.tasks.*": {"queue": "heavy"},
    "apps.forecasting.tasks.*": {"queue": "heavy"},
}
CELERY_BEAT_SCHEDULE = {
    "premarket-pipeline": {
        "task": "apps.pipeline.tasks.scheduled_pipeline_task",
        "schedule": crontab(hour=8, minute=30, day_of_week="mon-fri"),
        "kwargs": {"profile": "premarket"},
    },
    "close-pipeline": {
        "task": "apps.pipeline.tasks.scheduled_pipeline_task",
        "schedule": crontab(hour=16, minute=15, day_of_week="mon-fri"),
        "kwargs": {"profile": "close"},
    },
    "news-event-poll": {
        "task": "apps.pipeline.tasks.poll_news_events_task",
        "schedule": crontab(minute="*/15", hour="9-16", day_of_week="mon-fri"),
    },
    "assistant-retention": {
        "task": "apps.assistant.tasks.enforce_retention_task",
        "schedule": crontab(hour=2, minute=0),
    },
}

ARVIA = {
    "MODELS_REPO_PATH": env("ARVIA_MODELS_REPO_PATH", str(BASE_DIR.parent / "Arvia_models")),
    "DATA_DIR": env("ARVIA_DATA_DIR", str(BASE_DIR / "data")),
    "DEVICE": env("ARVIA_DEVICE", "cpu"),
    "PRICE_HISTORY_DAYS": 900,
    "FEATURE_LOOKBACK_ROWS": 420,
    "MIN_FEATURE_ROWS": 120,
    "HORIZONS": [5, 20, 60],
    "PRIMARY_HORIZON": 5,
    "MAX_UNIVERSE": 10,
    "STALE_PRICE_BDAYS": 2,
    "STALE_NEWS_HOURS": 72,
    "MIN_NEWS_ITEMS": 5,
    "SENTIMENT_BACKEND": env("ARVIA_SENTIMENT_BACKEND", "auto"),
    "SENTIMENT_MODEL": "ProsusAI/finbert",
    "SENTIMENT_BATCH": 16,
    "SENTIMENT_MAX_LEN": 256,
    "SENTIMENT_QUANTIZE": True,
    "DIGEST_LOOKBACK_DAYS": 3,
    "DIGEST_HALFLIFE_HOURS": 36,
    "EVENT_SCORE_THRESHOLD": 0.8,
    "EVENT_CONFIDENCE_THRESHOLD": 0.85,
    "FUSION_WEIGHTS": {"forecast": 0.5, "sentiment": 0.3, "correlation": 0.2},
    "NEUTRAL_BAND": 0.12,
    "CORR_WINDOW": 60,
    "CORR_TOP_PEERS": 3,
    "CORR_SHRINKAGE": True,
    "CORR_BREAKDOWN_DELTA": 0.15,
    "LATENCY_BUDGET_SECONDS": 300,
    "PIPELINE_WORKERS": 4,
    "COST_BPS": {"NSE": 10, "BSE": 10, "NASDAQ": 7, "NYSE": 7},
    "BOOTSTRAP_RESAMPLES": 2000,
    "NEWSAPI_KEY": env("NEWSAPI_KEY", ""),
    "LLM": {
        "BACKEND": env("ARVIA_LLM_BACKEND", "ollama"),
        "URL": env("ARVIA_LLM_URL", "http://localhost:11434"),
        "MODEL": env("ARVIA_LLM_MODEL", "llama3.1"),
        "TIMEOUT": 60,
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "apps.core.logging.RequestIDFilter"}},
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s"}
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard", "filters": ["request_id"]}
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}

if not DEBUG:
    SECURE_SSL_REDIRECT = env("DJANGO_SSL_REDIRECT", "1", bool)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
