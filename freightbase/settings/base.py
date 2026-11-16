from pathlib import Path
from datetime import timedelta
from decouple import config
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = config("SECRET_KEY", default="dev-insecure-change-me-at-least-32-bytes")
DEBUG = config("DEBUG", default=False, cast=bool)
BASE_DOMAIN = config("BASE_DOMAIN", default="localhost")
# Web addresses put into emailed links (invites, password resets). The API
# lives on api.<site>, so the site and the console default to that site.
_SITE_DOMAIN = BASE_DOMAIN[4:] if BASE_DOMAIN.startswith("api.") else BASE_DOMAIN
_LOCAL_SITE = _SITE_DOMAIN in ("localhost", "127.0.0.1")
APP_SITE_URL = config("APP_SITE_URL", default="http://localhost:3000" if _LOCAL_SITE else f"https://{_SITE_DOMAIN}")
CONSOLE_URL = config("CONSOLE_URL", default="http://console.localhost:3000" if _LOCAL_SITE else f"https://console.{_SITE_DOMAIN}")

# Online subscription payments (apps.integrations.payments). Empty = off:
# workspaces see bank-transfer instructions and Finance records payments in
# the console. "sandbox" = fake provider for development and testing.
PAYMENT_PROVIDER = config("PAYMENT_PROVIDER", default="")
PAYMENT_WEBHOOK_SECRET = config("PAYMENT_WEBHOOK_SECRET", default="")
# Days a lapsed paid subscription stays "past due" (full access, warnings)
# before it becomes "limited".
PAYMENT_GRACE_DAYS = config("PAYMENT_GRACE_DAYS", default=7, cast=int)
# The sandbox lets anyone mark a test checkout paid: only ever on dev boxes.
PAYMENT_ALLOW_SANDBOX = config("PAYMENT_ALLOW_SANDBOX", default=DEBUG, cast=bool)
# Leading-dot entries match every subdomain (Django host-matching), so each
# tenant's <schema>.<BASE_DOMAIN> is accepted.
ALLOWED_HOSTS = [h.strip() for h in config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",") if h.strip()]
ALLOWED_HOSTS += [f".{BASE_DOMAIN}", ".localhost"]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in config("CSRF_TRUSTED_ORIGINS", default="").split(",") if o.strip()]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ── django-tenants: schema-per-tenant ─────────────────────────────────────
# SHARED_APPS live in the public schema; TENANT_APPS get a private schema per
# tenant company. apps.tenants is first so our management commands win.
SHARED_APPS = [
    "apps.tenants",
    "django_tenants",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.admin",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "apps.core",
    "apps.integrations",
    "apps.accounts",
    "apps.billing",
    "apps.analytics",
    # The founders' Platform console (console.<domain>): public schema only.
    "apps.console",
]

# Domain apps are ported into here in Phase 2 (transportation, clearance,
# finance, fuel, bond, ...). Each becomes a per-tenant app.
TENANT_APPS = [
    "apps.branches",
    "apps.departments",
    "apps.directory",
    "apps.fleet",
    "apps.transportation",
    "apps.clearance",
    "apps.finance",
    "apps.fuel",
    "apps.notifications",
    "apps.bond",
    "apps.cash",
    "apps.documents",
    "apps.letters",
    "apps.sequences",
]

INSTALLED_APPS = list(SHARED_APPS) + [a for a in TENANT_APPS if a not in SHARED_APPS]

TENANT_MODEL = "tenants.Tenant"
TENANT_DOMAIN_MODEL = "tenants.Domain"
DATABASE_ROUTERS = ("django_tenants.routers.TenantSyncRouter",)
# Skip Tenant rows whose Postgres schema was never created (pending/failed
# signup). Without this, migrate_schemas --tenant dies on the first ghost.
GET_EXECUTOR_FUNCTION = "apps.tenants.migration_executors.get_executor"

# ── Database (PostgreSQL — required by django-tenants) ─────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django_tenants.postgresql_backend",
        "NAME": config("DB_NAME", default="freightbase"),
        "USER": config("DB_USER", default="postgres"),
        "PASSWORD": config("DB_PASSWORD", default="postgres"),
        "HOST": config("DB_HOST", default="db"),
        "PORT": config("DB_PORT", default="5432"),
    }
}

CELERY_BROKER_URL = config("REDIS_URL", default="redis://redis:6379/0")
CELERY_RESULT_BACKEND = config("REDIS_URL", default="redis://redis:6379/0")
CELERY_TASK_ALWAYS_EAGER = config("CELERY_TASK_ALWAYS_EAGER", default=False, cast=bool)
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
# Requires celery beat in deploy compose — see docker-compose.prod.yml.j2
CELERY_BEAT_SCHEDULE = {
    "expire-ended-trials": {
        "task": "apps.billing.tasks.trial_expiry.expire_ended_trials",
        "schedule": crontab(hour=2, minute=0),
    },
    "reconcile-pending-checkouts": {
        "task": "apps.billing.tasks.payments.reconcile_pending_checkouts",
        "schedule": crontab(minute="*/10"),
    },
    "sweep-subscriptions": {
        "task": "apps.billing.tasks.payments.sweep_subscriptions",
        "schedule": crontab(hour=2, minute=30),
    },
    "notify-trials-expiring-soon": {
        "task": "apps.billing.tasks.trial_expiry.notify_trials_expiring_soon",
        "schedule": crontab(hour=6, minute=0),
    },
}

AUTH_USER_MODEL = "accounts.User"

# Was entirely unset before Module 1 Phase D — Django defaults
# AUTH_PASSWORD_VALIDATORS to [], so every validate_password() call anywhere
# in the project (registration, change-password, password-reset-confirm)
# was silently a no-op. Phase D's ChangePasswordView/PasswordResetConfirmView
# both call validate_password() expecting it to actually reject weak
# passwords, so this needed to be real, not just those two call sites.
AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.EmailBackend",
    "django.contrib.auth.backends.ModelBackend",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_RATES": {
        "otp_request": "3/min",
        "otp_verify": "10/min",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    # Sign-in records last_login: the console's "last active" per workspace.
    "UPDATE_LAST_LOGIN": True,
}

# ── Integrations (SHARED — no tenant models) ───────────────────────────────
SMS_PROVIDER = config("SMS_PROVIDER", default="nextsms")
SMS_USERNAME = config("SMS_USERNAME", default="")
SMS_PASSWORD = config("SMS_PASSWORD", default="")
SMS_BASE_URL = config("SMS_BASE_URL", default="https://messaging-service.co.tz")
SMS_SENDER_NAME = config("SMS_SENDER_NAME", default="FREIGHTBASE")
SMS_BRAND_NAME = config("SMS_BRAND_NAME", default="Shehena")
OTP_SMS_TEMPLATE = config(
    "OTP_SMS_TEMPLATE",
    default=(
        "Karibu {brand}. Tumefurahi umejiunga nasi. "
        "Nambari yako ya uthibitisho ni {code}. "
        "Your verification code is {code}."
    ),
)

EMAIL_PROVIDER = config("EMAIL_PROVIDER", default="django_smtp")
EMAIL_HOST = config("EMAIL_HOST", default="")

OTP_CODE_LENGTH = config("OTP_CODE_LENGTH", default=6, cast=int)
OTP_EXPIRY_SECONDS = config("OTP_EXPIRY_SECONDS", default=300, cast=int)
OTP_MAX_ATTEMPTS = config("OTP_MAX_ATTEMPTS", default=5, cast=int)
OTP_REQUEST_RATE_LIMIT = config("OTP_REQUEST_RATE_LIMIT", default=3, cast=int)
OTP_REQUEST_RATE_WINDOW_SECONDS = config("OTP_REQUEST_RATE_WINDOW_SECONDS", default=600, cast=int)

ONBOARDING_ACCESS_LIFETIME = timedelta(minutes=30)


def _spectacular_servers():
    """Swagger Try-it-out hosts. Public routes hit the apex; everything else
    needs a tenant subdomain. Local docker-compose publishes the API on 8010."""
    if DEBUG or BASE_DOMAIN in ("localhost", "127.0.0.1"):
        return [
            {
                "url": "http://localhost:8010",
                "description": "Public (apex) — register, resolve, onboarding, plans",
            },
            {
                "url": "http://{tenant}.localhost:8010",
                "description": "Tenant workspace",
                "variables": {"tenant": {"default": "demo"}},
            },
        ]
    return [
        {
            "url": f"https://{BASE_DOMAIN}",
            "description": "Public (apex) — register, resolve, onboarding, plans",
        },
        {
            "url": f"https://{{tenant}}.{BASE_DOMAIN}",
            "description": "Tenant workspace",
            "variables": {"tenant": {"default": "demo"}},
        },
    ]


SPECTACULAR_SETTINGS = {
    "TITLE": "Freightbase API",
    "DESCRIPTION": (
        "Multi-tenant logistics, clearing & forwarding platform.\n\n"
        "Public routes (register, resolve, OTP/onboarding, invite, plans) are "
        "served on the API apex. Every other route requires a tenant "
        "subdomain. Authenticate with JWT Bearer via Authorize; use the "
        "Servers dropdown to switch between apex and a tenant host."
    ),
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVERS": _spectacular_servers(),
}

# TenantMainMiddleware resolves the tenant from the request subdomain
# (<schema>.<BASE_DOMAIN>) and switches the Postgres schema, so each tenant
# gets its own branded URL. The apex (BASE_DOMAIN) maps to the public schema.
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django_tenants.middleware.main.TenantMainMiddleware",
    # After the tenant is known: unpaid ("limited") workspaces are read-only.
    "apps.billing.middleware.LimitedSubscriptionMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "freightbase.urls"
PUBLIC_SCHEMA_URLCONF = "freightbase.urls_public"
WSGI_APPLICATION = "freightbase.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Dar_es_Salaam"
USE_I18N = True
USE_TZ = True

CORS_ALLOWED_ORIGINS = [o.strip() for o in config("CORS_ALLOWED_ORIGINS", default="").split(",") if o.strip()]
# Swagger UI on the API apex issues Try-it-out calls to tenant hosts, which
# is cross-origin. Include local + current and legacy production apexes.
for _swagger_origin in (
    "http://localhost:8010",
    "https://api.shehena.co.tz",
    "https://api.shehena.kezmak.co.tz",
):
    if _swagger_origin not in CORS_ALLOWED_ORIGINS:
        CORS_ALLOWED_ORIGINS.append(_swagger_origin)
CORS_ALLOW_CREDENTIALS = True
# The default headers plus Idempotency-Key, so a client that sends the key as a
# header (rather than in the body) is not blocked by the browser's preflight.
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "idempotency-key")
# Tenant frontends live on dynamic subdomains, so a per-origin whitelist can't
# work — regexes cover <tenant>.<domain>. Extra prod regexes come from the env
# (comma-separated) so new frontend domains never need a code change.
# Apex localhost / 127.0.0.1 are not covered by the tenant regex (no subdomain)
# and are needed when a local Next.js app talks to the production API.
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^http://[a-z0-9-]+\.localhost:\d+$",
    r"^http://localhost:\d+$",
    r"^http://127\.0\.0\.1:\d+$",
]
CORS_ALLOWED_ORIGIN_REGEXES += [r.strip() for r in config("CORS_ORIGIN_REGEXES", default="").split(",") if r.strip()]


# Logging: print warnings and errors -- including the traceback of every 500 --
# to stderr, which `docker compose logs web` shows. Without this Django only
# mails crashes to ADMINS (none are set), so production errors left no trace.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "[{asctime}] {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "root": {"handlers": ["console"], "level": config("LOG_LEVEL", default="WARNING")},
    "loggers": {
        # Unhandled request exceptions (500s) with their tracebacks.
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
