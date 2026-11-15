from decouple import config
from .base import *  # noqa

DEBUG = True
CELERY_TASK_ALWAYS_EAGER = config("CELERY_TASK_ALWAYS_EAGER", default=True, cast=bool)
CORS_ALLOW_ALL_ORIGINS = True

# Remote-DB local dev only (start_dev_with_remote_db.sh sets this): map
# localhost / <sub>.localhost onto the remote DB's real domains. Read-only.
if DEBUG and config("DEV_LOCALHOST_TENANT_ALIAS", default=False, cast=bool):
    MIDDLEWARE = [
        "apps.tenants.dev_middleware.LocalhostAliasTenantMiddleware"
        if m == "django_tenants.middleware.main.TenantMainMiddleware" else m
        for m in MIDDLEWARE
    ]
